# SPDX-License-Identifier: Apache-2.0
"""Cloud reader protocol, fragmented frames, and saved settings on the host."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MUSE = ROOT / 'components/muse'
JSON = ROOT / 'managed_components/espressif__cjson/cJSON'


class MuseTtsTest(unittest.TestCase):
    def compile_run(self, source, extra=()):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            code = temp / 'test.c'
            code.write_text(source, encoding='utf-8')
            binary = temp / 'tts-test'
            command = [*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                       '-I', str(MUSE), '-I', str(JSON), str(code), *map(str, extra), '-o', str(binary)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)

    def test_protocol_and_fragmented_audio_events(self):
        worker = (MUSE / 'muse_tts.c').read_text(encoding='utf-8')
        current = worker[worker.index('static bool current('):worker.index('static void finish(')]
        connection = worker[worker.index('typedef struct {\n    uint32_t ticket;'):worker.index('static bool audio_delta(')]
        event = worker[worker.index('static void websocket_event('):worker.index('static bool send_json(')]
        prefix = r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"
#include "muse_tts_protocol.h"
#define TTS_EVENT_BYTES 131072
#define portMAX_DELAY 1
static int s_lock = 1;
static uint32_t s_ticket = 7;
static void xSemaphoreTake(int lock, int wait) { assert(lock == 1 && wait == 1); }
static void xSemaphoreGive(int lock) { assert(lock == 1); }
typedef const char *esp_event_base_t;
enum { WEBSOCKET_EVENT_DISCONNECTED, WEBSOCKET_EVENT_ERROR, WEBSOCKET_EVENT_DATA };
typedef struct { const char *data_ptr; int data_len; bool fin; uint8_t op_code;
                 int payload_len, payload_offset; } esp_websocket_event_data_t;
'''
        stub_audio = r'''
static int audio_calls;
static bool accept_audio = true;
static bool audio_delta(const char *text, size_t len, void *arg) {
    assert(arg && len == strlen(text)); audio_calls++; return accept_audio;
}
'''
        cases = r'''
static void frame(connection_t *c, const char *text, int count, int total, int offset, int opcode, bool fin) {
    esp_websocket_event_data_t e = {text, count, fin, opcode, total, offset};
    websocket_event(c, NULL, WEBSOCKET_EVENT_DATA, &e);
}
static void whole(connection_t *c, const char *json) {
    frame(c, json, strlen(json), strlen(json), 0, 1, true);
}
int main(void) {
    const char *text = "繁體中文：\"臺灣\"\n第二行\\測試";
    char *json = muse_tts_response_json(text);
    cJSON *root = cJSON_Parse(json);
    cJSON *response = cJSON_GetObjectItem(root, "response");
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(response,"conversation")), "none"));
    cJSON *message = cJSON_GetArrayItem(cJSON_GetObjectItem(response,"input"), 0);
    cJSON *part = cJSON_GetArrayItem(cJSON_GetObjectItem(message,"content"), 0);
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(part,"text")), text));
    assert(cJSON_GetArraySize(cJSON_GetObjectItem(response,"output_modalities")) == 1);
    cJSON_Delete(root); cJSON_free(json);
    json = muse_tts_session_json("marin"); root = cJSON_Parse(json);
    cJSON *session = cJSON_GetObjectItem(root,"session");
    cJSON *audio = cJSON_GetObjectItem(session,"audio");
    assert(cJSON_IsNull(cJSON_GetObjectItem(cJSON_GetObjectItem(audio,"input"),"turn_detection")));
    cJSON *output = cJSON_GetObjectItem(audio,"output");
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(output,"voice")), "marin"));
    assert(cJSON_GetObjectItem(cJSON_GetObjectItem(output,"format"),"rate")->valueint == 24000);
    assert(!cJSON_GetObjectItem(root,"api_key"));
    cJSON_Delete(root); cJSON_free(json);
    assert(muse_tts_text_prefix("臺灣A", 2) == 0);
    assert(muse_tts_text_prefix("臺灣A", 3) == 3);
    assert(muse_tts_text_prefix("臺灣A", 5) == 3);
    assert(muse_tts_text_prefix("臺灣A", 7) == 7);
    assert(muse_tts_text_prefix("\xe8\x87", 5) == 0);
    assert(muse_tts_text_prefix("\xed\xa0\x80", 3) == 0);
    assert(muse_tts_text_prefix("\xf4\x90\x80\x80", 4) == 0);
    assert(muse_tts_parse_event("{bad",4,NULL,NULL) == MUSE_TTS_EVENT_ERROR);
    const char *failed="{\"type\":\"response.done\",\"response\":{\"status\":\"failed\"}}";
    assert(muse_tts_parse_event(failed,strlen(failed),NULL,NULL) == MUSE_TTS_EVENT_ERROR);
    const char *missing="{\"type\":\"response.output_audio.delta\"}";
    assert(muse_tts_parse_event(missing,strlen(missing),audio_delta,NULL) == MUSE_TTS_EVENT_ERROR);
    connection_t c = {0}; c.ticket=7;
    c.json=malloc(TTS_EVENT_BYTES+1); assert(c.json);
    const char *ready="{\"type\":\"session.updated\"}";
    size_t len=strlen(ready);
    frame(&c,ready,8,len,0,1,true); assert(!atomic_load(&c.ready));
    frame(&c,ready+8,len-8,len,8,1,true); assert(atomic_load(&c.ready));
    atomic_store(&c.ready,false);
    frame(&c,ready,8,8,0,1,false); assert(!atomic_load(&c.ready));
    frame(&c,ready+8,len-8,len-8,0,0,true); assert(atomic_load(&c.ready));
    whole(&c,"{\"type\":\"response.output_audio.delta\",\"delta\":\"AAABAA==\"}");
    assert(audio_calls==1 && !atomic_load(&c.failed));
    s_ticket=8;
    whole(&c,"{\"type\":\"response.output_audio.delta\",\"delta\":\"AAABAA==\"}");
    assert(audio_calls==1); /* cancelled generations cannot publish more audio */
    s_ticket=7;
    whole(&c,"{\"type\":\"response.done\",\"response\":{\"status\":\"completed\"}}");
    assert(atomic_load(&c.ended));
    websocket_event(&c,NULL,WEBSOCKET_EVENT_DISCONNECTED,NULL);
    assert(!atomic_load(&c.failed));
    atomic_store(&c.ended,false);
    websocket_event(&c,NULL,WEBSOCKET_EVENT_DISCONNECTED,NULL);
    assert(atomic_load(&c.failed));
    atomic_store(&c.failed,false);
    frame(&c,"x",TTS_EVENT_BYTES+1,TTS_EVENT_BYTES+1,0,1,true);
    assert(atomic_load(&c.failed));
    free(c.json);
    return 0;
}
'''
        self.compile_run(prefix + current + connection + stub_audio + event + cases,
                         (MUSE / 'muse_tts_protocol.c', JSON / 'cJSON.c'))

    def test_tts_switch_and_api_key_persist_without_affecting_speaker(self):
        source = re.sub(r'^#include .*$', '', (MUSE / 'muse_settings.c').read_text(), flags=re.M)
        header = re.sub(r'^#include .*$', '', (MUSE / 'muse_settings.h').read_text(), flags=re.M)
        header = header.replace('#pragma once', '')
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "host_compat.h"
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_INVALID_SIZE 1
#define ESP_ERR_INVALID_ARG 2
#define ESP_ERR_NVS_NO_FREE_PAGES 3
#define ESP_ERR_NVS_NEW_VERSION_FOUND 4
#define CONFIG_MUSE_DEFAULT_VOLUME 70
#define NVS_READWRITE 1
#define portMAX_DELAY 1
#define ESP_LOGI(tag, ...) ((void)(tag))
#define ESP_LOGW(tag, ...) ((void)(tag))
#define ESP_ERROR_CHECK(value) assert((value)==0)
typedef int SemaphoreHandle_t;
typedef int nvs_handle_t;
static int persisted_tts=-1, commits, changes;
static char persisted_key[513];
static int xSemaphoreCreateMutex(void){return 1;}
static void xSemaphoreTake(int lock,int wait){assert(lock && wait);}
static void xSemaphoreGive(int lock){assert(lock);}
static int nvs_flash_init(void){return 0;}
static int nvs_flash_erase(void){assert(0);return 0;}
static int nvs_open(const char *ns,int mode,int *handle){assert(!strcmp(ns,"muse")&&mode==1);*handle=1;return 0;}
static int nvs_get_u8(int h,const char *key,uint8_t *value){
    assert(h); if(!strcmp(key,"tts_on")&&persisted_tts>=0){*value=persisted_tts;return 0;} return -1;
}
static int nvs_get_u16(int h,const char *key,uint16_t *value){(void)h;(void)key;(void)value;return -1;}
static int nvs_get_str(int h,const char *key,char *out,size_t *len){
    assert(h); if(strcmp(key,"tts_key"))return -1;
    assert(*len>=strlen(persisted_key)+1);strcpy(out,persisted_key);return 0;
}
static int nvs_set_u8(int h,const char *key,uint8_t value){assert(h);if(!strcmp(key,"tts_on"))persisted_tts=value;return 0;}
static int nvs_set_u16(int h,const char *key,uint16_t value){(void)h;(void)key;(void)value;return 0;}
static int nvs_set_str(int h,const char *key,const char *value){
    assert(h);if(!strcmp(key,"tts_key"))strcpy(persisted_key,value);return 0;
}
static int nvs_commit(int h){assert(h);commits++;return 0;}
static bool muse_link_wifi_get(char *ssid,char *pass){(void)ssid;(void)pass;return false;}
static bool muse_link_wifi_set(const char *ssid,const char *pass){(void)ssid;(void)pass;return false;}
'''
        cases = r'''
static void changed(muse_setting_t what){assert(what==MUSE_SETTING_TTS);changes++;}
int main(void){
    assert(muse_settings_init()==ESP_OK);
    assert(!muse_settings_tts_on()&&!muse_settings_tts_configured()&&muse_settings_speaker_on());
    muse_settings_set_listener(changed);
    assert(muse_settings_set_tts_key("sk-test-only") == ESP_OK);
    muse_settings_set_tts_on(true);
    assert(muse_settings_tts_on()&&persisted_tts==1&&changes==2);
    assert(muse_settings_speaker_on());
    s.tts_on=false; s.tts_key[0]=0; /* cold boot loads both saved values */
    assert(muse_settings_init()==ESP_OK);
    assert(muse_settings_tts_on()&&muse_settings_tts_configured());
    char key[MUSE_TTS_KEY_MAX+1]; muse_settings_tts_key(key); assert(!strcmp(key,"sk-test-only"));
    int saved=commits;
    assert(muse_settings_set_tts_key("bad\r\nheader")==ESP_ERR_INVALID_ARG);
    char large[514];memset(large,'x',sizeof(large));large[513]=0;
    assert(muse_settings_set_tts_key(large)==ESP_ERR_INVALID_SIZE&&commits==saved);
    muse_settings_set_tts_on(false);assert(!muse_settings_tts_on()&&muse_settings_speaker_on());
    assert(muse_settings_set_tts_key("")==ESP_OK&&!muse_settings_tts_configured());
    return 0;
}
'''
        prefix = prefix.replace('#include "host_compat.h"',
                                '#include "' + str(ROOT / 'tests/host_compat.h').replace('\\','/') + '"')
        self.compile_run(prefix + header + source + cases)

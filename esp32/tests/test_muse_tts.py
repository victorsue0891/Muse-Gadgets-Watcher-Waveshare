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
        worker = (MUSE / 'muse_openai_tts.c').read_text(encoding='utf-8')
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
        import shutil
        from test_muse_ptt_ui import FAKE_HEADERS, LINK_GC
        from host_sanitizers import sanitizer_flags
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            for source in MUSE.glob('*.h'):
                shutil.copyfile(source, stage / source.name)
            shutil.copyfile(MUSE / 'muse_settings.c', stage / 'muse_settings.c')
            shutil.copyfile(ROOT / 'tests/muse_ptt_ui_fakes.h', stage / 'muse_ptt_ui_fakes.h')
            for name in FAKE_HEADERS:
                header = stage / name
                header.parent.mkdir(parents=True, exist_ok=True)
                header.write_text('#include "muse_ptt_ui_fakes.h"\n')
            (stage / 'sdkconfig.h').write_text('#define CONFIG_MUSE_TTS 1\n#define CONFIG_MUSE_DEFAULT_VOLUME 70\n')
            exe = str(stage / 'tts-settings')
            subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=gnu11',
                            '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function',
                            '-DESP_ERR_INVALID_ARG=0x102', '-DESP_ERR_INVALID_SIZE=0x104',
                            '-ffunction-sections', '-fdata-sections', *LINK_GC, *sanitizer_flags(),
                            '-include', str(ROOT / 'tests/host_compat.h'), '-I', tmp,
                            str(ROOT / 'tests/muse_tts_settings_harness.c'), '-o', exe], check=True)
            subprocess.run([exe], check=True, env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0:halt_on_error=1'})

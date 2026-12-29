// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include "esp_log.h"
#undef ESP_LOGI
#undef ESP_LOGW
#define ESP_LOGI(tag, ...) ((void)(tag))
#define ESP_LOGW(tag, ...) ((void)(tag))
#include "muse_settings.c"

static int stored_tts = -1;
static char stored_key[MUSE_TTS_KEY_MAX + 1];
static unsigned commits, notices;

esp_err_t nvs_flash_init(void) { return ESP_OK; }
esp_err_t nvs_flash_erase(void) { assert(!"must preserve pairing"); return ESP_FAIL; }
esp_err_t nvs_open(const char *ns, nvs_open_mode_t mode, nvs_handle_t *h)
{
    assert(!strcmp(ns, "muse") && mode == NVS_READWRITE);
    *h = 1;
    return ESP_OK;
}
esp_err_t nvs_get_u8(nvs_handle_t h, const char *key, uint8_t *v)
{
    assert(h == 1);
    if (!strcmp(key, "tts_on") && stored_tts >= 0) { *v = stored_tts; return ESP_OK; }
    return ESP_FAIL;
}
esp_err_t nvs_get_u16(nvs_handle_t h, const char *key, uint16_t *v) { return ESP_FAIL; }
esp_err_t nvs_get_str(nvs_handle_t h, const char *key, char *v, size_t *n)
{
    if (strcmp(key, "tts_key")) return ESP_FAIL;
    assert(*n > strlen(stored_key));
    strcpy(v, stored_key);
    return ESP_OK;
}
esp_err_t nvs_set_u8(nvs_handle_t h, const char *key, uint8_t v)
{
    assert(h == 1 && !strcmp(key, "tts_on")); stored_tts = v; return ESP_OK;
}
esp_err_t nvs_set_str(nvs_handle_t h, const char *key, const char *v)
{
    assert(h == 1 && !strcmp(key, "tts_key")); strcpy(stored_key, v); return ESP_OK;
}
esp_err_t nvs_commit(nvs_handle_t h) { assert(h == 1); ++commits; return ESP_OK; }
SemaphoreHandle_t xSemaphoreCreateMutex(void) { return (void *)1; }
BaseType_t xSemaphoreTake(SemaphoreHandle_t h, TickType_t wait) { assert(h == (void *)1); return pdTRUE; }
BaseType_t xSemaphoreGive(SemaphoreHandle_t h) { assert(h == (void *)1); return pdTRUE; }
#ifdef _WIN32
/* PE linkers resolve references before dropping unused functions. These paths
 * are unrelated to TTS and must never be taken by this harness. */
BaseType_t xTaskCreate(void (*fn)(void *), const char *name, unsigned stack,
                      void *arg, unsigned priority, TaskHandle_t *task)
{ assert(!"unexpected chat task"); return 0; }
void vTaskDelete(TaskHandle_t task) { assert(!"unexpected task deletion"); }
esp_err_t nvs_erase_key(nvs_handle_t h, const char *key) { assert(!"unexpected erase"); return ESP_FAIL; }
void nvs_close(nvs_handle_t h) { assert(!"unexpected alternate namespace"); }
esp_err_t nvs_set_u16(nvs_handle_t h, const char *key, uint16_t value) { assert(!"unexpected sleep write"); return ESP_FAIL; }
bool muse_link_wifi_get(char *ssid, char *pass) { assert(!"unexpected Wi-Fi read"); return false; }
bool muse_link_wifi_set(const char *ssid, const char *pass) { assert(!"unexpected Wi-Fi write"); return false; }
#endif
static void changed(muse_setting_t what) { assert(what == MUSE_SETTING_TTS); ++notices; }

int main(void)
{
    assert(muse_settings_init() == ESP_OK);
    assert(!muse_settings_tts_on() && !muse_settings_tts_configured());
    bool speaker = muse_settings_speaker_on();
    muse_settings_set_listener(changed);
    assert(muse_settings_set_tts_key("sk-test-only") == ESP_OK);
    muse_settings_set_tts_on(true);
    assert(stored_tts == 1 && notices == 2);
    s.tts_on = false; s.tts_key[0] = 0;
    assert(muse_settings_init() == ESP_OK);
    assert(muse_settings_tts_on() && muse_settings_tts_configured());
    char key[MUSE_TTS_KEY_MAX + 1]; muse_settings_tts_key(key);
    assert(!strcmp(key, "sk-test-only"));
    unsigned before = commits;
    assert(muse_settings_set_tts_key("bad\r\nheader") == ESP_ERR_INVALID_ARG);
    char large[MUSE_TTS_KEY_MAX + 2]; memset(large, 'x', sizeof(large)); large[sizeof(large)-1] = 0;
    assert(muse_settings_set_tts_key(large) == ESP_ERR_INVALID_SIZE && commits == before);
    muse_settings_set_tts_on(false);
    assert(!muse_settings_tts_on() && muse_settings_speaker_on() == speaker);
    assert(muse_settings_set_tts_key("") == ESP_OK && !muse_settings_tts_configured());
    return 0;
}

// SPDX-License-Identifier: Apache-2.0
#include "muse_openai_tts.h"
#include "muse_tts_protocol.h"

#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "esp_crt_bundle.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_websocket_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "mbedtls/base64.h"
#include "muse_settings.h"

#define TTS_TEXT_BYTES 1024
#define TTS_STREAM_BYTES (64 * 1024)
#define TTS_EVENT_BYTES (128 * 1024)
#define TTS_DECODE_BYTES (TTS_EVENT_BYTES * 3 / 4)
#define TTS_TIMEOUT_US (120LL * 1000000)
#define TTS_MAX_AUDIO_BYTES (24000 * 2 * 90)

static const char *TAG = "muse_tts";
typedef struct { uint32_t ticket; char text[TTS_TEXT_BYTES]; } request_t;
static QueueHandle_t s_jobs;
static StreamBufferHandle_t s_audio;
static SemaphoreHandle_t s_lock;
static atomic_bool s_initialized;
static uint32_t s_ticket;
static bool s_done, s_failed;

/* All cross-task buffer operations, including reset, hold this lock. No
 * blocking stream-buffer send/receive occurs while another task could reset. */
static bool current(uint32_t ticket)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    bool matches = ticket == s_ticket;
    xSemaphoreGive(s_lock);
    return matches;
}

static void finish(uint32_t ticket, bool failed)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (ticket == s_ticket) {
        s_done = true;
        s_failed = failed;
    }
    xSemaphoreGive(s_lock);
}

typedef struct {
    uint32_t ticket;
    char *json;
    uint8_t *decoded;
    size_t used, frame_used, audio_bytes;
    atomic_bool created, ready, ended, failed;
} connection_t;

static bool audio_delta(const char *base64, size_t len, void *arg)
{
    connection_t *c = arg;
    size_t bytes = 0;
    if (mbedtls_base64_decode(c->decoded, TTS_DECODE_BYTES, &bytes,
                             (const unsigned char *)base64, len) || !bytes || (bytes & 1) ||
        c->audio_bytes + bytes > TTS_MAX_AUDIO_BYTES) return false;
    size_t offset = 0;
    int64_t deadline = esp_timer_get_time() + TTS_TIMEOUT_US;
    while (offset < bytes) {
        if (atomic_load(&c->failed)) return false;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        if (c->ticket != s_ticket) {
            xSemaphoreGive(s_lock);
            return false;
        }
        size_t room = xStreamBufferSpacesAvailable(s_audio) & ~(size_t)1;
        size_t n = bytes - offset < room ? bytes - offset : room;
        if (n) offset += xStreamBufferSend(s_audio, c->decoded + offset, n, 0);
        xSemaphoreGive(s_lock);
        if (esp_timer_get_time() > deadline) return false;
        if (offset < bytes) vTaskDelay(pdMS_TO_TICKS(10));
    }
    c->audio_bytes += bytes;
    return true;
}

static void websocket_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)base;
    connection_t *c = arg;
    if (!current(c->ticket)) return;
    if (id == WEBSOCKET_EVENT_DISCONNECTED || id == WEBSOCKET_EVENT_ERROR) {
        if (!atomic_load(&c->ended)) atomic_store(&c->failed, true);
        return;
    }
    if (id != WEBSOCKET_EVENT_DATA) return;
    esp_websocket_event_data_t *e = data;
    if (e->op_code != 0x1 && e->op_code != 0x0) return;
    if (e->payload_offset == 0) {
        c->frame_used = 0;
        if (e->op_code == 0x1) c->used = 0;
    }
    if (e->data_len < 0 || e->payload_offset < 0 || e->payload_len < 0 ||
        (size_t)e->payload_offset != c->frame_used ||
        (size_t)e->data_len > TTS_EVENT_BYTES - c->used) {
        atomic_store(&c->failed, true);
        return;
    }
    memcpy(c->json + c->used, e->data_ptr, e->data_len);
    c->used += e->data_len;
    c->frame_used += e->data_len;
    if (c->frame_used != (size_t)e->payload_len || !e->fin) return;
    c->json[c->used] = '\0';
    muse_tts_event_t event = muse_tts_parse_event(c->json, c->used, audio_delta, c);
    c->used = 0;
    switch (event) {
    case MUSE_TTS_EVENT_CREATED: atomic_store(&c->created, true); break;
    case MUSE_TTS_EVENT_READY: atomic_store(&c->ready, true); break;
    case MUSE_TTS_EVENT_DONE: atomic_store(&c->ended, true); break;
    case MUSE_TTS_EVENT_ERROR: atomic_store(&c->failed, true); break;
    default: break;
    }
}

static bool send_json(esp_websocket_client_handle_t client, char *json)
{
    if (!json) return false;
    size_t n = strlen(json);
    int sent = esp_websocket_client_send_text(client, json, n, pdMS_TO_TICKS(3000));
    cJSON_free(json);
    return sent == (int)n;
}

static void synthesize(const request_t *request)
{
    connection_t *c = heap_caps_calloc(1, sizeof(*c), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!c) { finish(request->ticket, true); return; }
    c->ticket = request->ticket;
    atomic_init(&c->created, false);
    atomic_init(&c->ready, false);
    atomic_init(&c->ended, false);
    atomic_init(&c->failed, false);
    c->json = heap_caps_malloc(TTS_EVENT_BYTES + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    c->decoded = heap_caps_malloc(TTS_DECODE_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char key[MUSE_TTS_KEY_MAX + 1], headers[MUSE_TTS_KEY_MAX + 64];
    muse_settings_tts_key(key);
    snprintf(headers, sizeof(headers), "Authorization: Bearer %s\r\n", key);
    memset(key, 0, sizeof(key));
    esp_websocket_client_config_t config = {
        .uri = "wss://api.openai.com/v1/realtime?model=" CONFIG_MUSE_TTS_MODEL,
        .headers = headers,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .disable_auto_reconnect = true,
        .task_name = "tts_socket",
        .task_stack = 6144,
        .task_prio = 4,
        .buffer_size = 2048,
        .network_timeout_ms = 15000,
    };
    esp_websocket_client_handle_t client = NULL;
    bool session_sent = false, response_sent = false, success = false, started = false;
    if (!c->json || !c->decoded) {
        ESP_LOGE(TAG, "reply buffers unavailable (PSRAM free=%u, largest=%u)",
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
                 (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM));
        goto cleanup;
    }
    client = esp_websocket_client_init(&config);
    if (!client) {
        ESP_LOGE(TAG, "WebSocket initialization failed");
        goto cleanup;
    }
    esp_err_t socket_error = esp_websocket_register_events(client, WEBSOCKET_EVENT_ANY, websocket_event, c);
    if (socket_error == ESP_OK) socket_error = esp_websocket_client_start(client);
    if (socket_error != ESP_OK) {
        ESP_LOGE(TAG, "WebSocket start failed: %s", esp_err_to_name(socket_error));
        goto cleanup;
    }
    started = true;
    int64_t until = esp_timer_get_time() + TTS_TIMEOUT_US;
    ESP_LOGI(TAG, "request %lu: synthesizing reply", (unsigned long)c->ticket);
    while (current(c->ticket) && esp_timer_get_time() < until && !atomic_load(&c->failed)) {
        if (atomic_load(&c->created) && !session_sent) {
            if (!send_json(client, muse_tts_session_json(CONFIG_MUSE_TTS_VOICE))) break;
            session_sent = true;
        }
        if (atomic_load(&c->ready) && !response_sent) {
            if (!send_json(client, muse_tts_response_json(request->text))) break;
            response_sent = true;
        }
        if (atomic_load(&c->ended)) {
            success = response_sent && c->audio_bytes > 0;
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
cleanup:
    /* Invalidate first on timeout/error so a callback waiting for buffer
     * room exits before stop() waits for the socket task. */
    finish(c->ticket, !success);
    if (client) {
        if (started) {
            /* A callback may be backpressured; marking failed also tells
             * audio_delta to leave its wait loop below. */
            atomic_store(&c->failed, true);
            esp_websocket_client_stop(client);
        }
        esp_websocket_client_destroy(client);
    }
    ESP_LOGI(TAG, "request %lu: %s, %u PCM bytes", (unsigned long)c->ticket,
             success ? "complete" : "stopped or unavailable", (unsigned)c->audio_bytes);
    heap_caps_free(c->json);
    heap_caps_free(c->decoded);
    memset(headers, 0, sizeof(headers));
    heap_caps_free(c);
}

static void worker(void *arg)
{
    (void)arg;
    request_t request;
    for (;;) {
        if (xQueueReceive(s_jobs, &request, portMAX_DELAY) == pdTRUE && current(request.ticket)) {
            synthesize(&request);
        }
    }
}

bool muse_openai_tts_init(void)
{
    if (atomic_load(&s_initialized)) return true;
    s_lock = xSemaphoreCreateMutex();
    s_audio = xStreamBufferCreateWithCaps(TTS_STREAM_BYTES, 1, MALLOC_CAP_SPIRAM);
    s_jobs = xQueueCreateWithCaps(1, sizeof(request_t), MALLOC_CAP_SPIRAM);
    if (s_lock && s_audio && s_jobs &&
        xTaskCreatePinnedToCoreWithCaps(worker, "muse_tts", 12 * 1024, NULL, 4, NULL, 0,
                                        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) == pdPASS) {
        /* Settings callbacks may cancel from another task while these
         * resources are being allocated. Publish only the complete worker. */
        atomic_store(&s_initialized, true);
        return true;
    }
    if (s_jobs) vQueueDeleteWithCaps(s_jobs);
    if (s_audio) vStreamBufferDeleteWithCaps(s_audio);
    if (s_lock) vSemaphoreDelete(s_lock);
    s_jobs = NULL; s_audio = NULL; s_lock = NULL;
    ESP_LOGW(TAG, "worker unavailable; using captions");
    return false;
}

uint32_t muse_openai_tts_start(const char *text)
{
    if (!text || !text[0] || !muse_settings_tts_on() || !muse_settings_speaker_on() || muse_settings_volume() <= 0 ||
        !muse_settings_tts_configured() || !muse_openai_tts_init()) return 0;
    request_t request;
    size_t n = muse_tts_text_prefix(text, sizeof(request.text) - 1);
    if (!n) return 0;
    memcpy(request.text, text, n);
    request.text[n] = '\0';
    xSemaphoreTake(s_lock, portMAX_DELAY);
    /* A switch or key may have changed while the worker was starting.
     * Serialize this check with cancel's generation change. */
    if (!muse_settings_tts_on() || !muse_settings_speaker_on() || muse_settings_volume() <= 0 ||
        !muse_settings_tts_configured()) {
        xSemaphoreGive(s_lock);
        return 0;
    }
    if (!++s_ticket) ++s_ticket;
    request.ticket = s_ticket;
    xStreamBufferReset(s_audio);
    s_done = s_failed = false;
    xSemaphoreGive(s_lock);
    xQueueOverwrite(s_jobs, &request);
    return request.ticket;
}

void muse_openai_tts_cancel(void)
{
    if (!atomic_load(&s_initialized)) return;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    ++s_ticket;
    xStreamBufferReset(s_audio);
    s_done = true;
    s_failed = false;
    xSemaphoreGive(s_lock);
}

size_t muse_openai_tts_read(uint32_t ticket, int16_t *pcm, size_t frames, bool *done, bool *failed)
{
    *done = *failed = false;
    if (!atomic_load(&s_initialized)) { *done = *failed = true; return 0; }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    size_t n = 0;
    if (ticket == s_ticket) {
        n = xStreamBufferReceive(s_audio, pcm, frames * sizeof(*pcm), 0);
        *failed = s_failed;
        *done = s_done && xStreamBufferBytesAvailable(s_audio) == 0;
    } else *done = *failed = true;
    xSemaphoreGive(s_lock);
    return n / sizeof(*pcm);
}

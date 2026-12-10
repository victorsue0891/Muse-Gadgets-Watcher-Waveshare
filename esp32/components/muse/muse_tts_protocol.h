// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <stdbool.h>
#include <stddef.h>

typedef enum {
    MUSE_TTS_EVENT_OTHER,
    MUSE_TTS_EVENT_CREATED,
    MUSE_TTS_EVENT_READY,
    MUSE_TTS_EVENT_AUDIO,
    MUSE_TTS_EVENT_DONE,
    MUSE_TTS_EVENT_ERROR,
} muse_tts_event_t;

typedef bool (*muse_tts_delta_cb_t)(const char *base64, size_t len, void *arg);

/* Returned JSON is owned by the caller and released with cJSON_free(). */
char *muse_tts_session_json(const char *voice);
char *muse_tts_response_json(const char *text);
muse_tts_event_t muse_tts_parse_event(const char *json, size_t len, muse_tts_delta_cb_t audio, void *arg);
/* Largest valid UTF-8 prefix fitting in cap bytes; never splits a glyph. */
size_t muse_tts_text_prefix(const char *text, size_t cap);

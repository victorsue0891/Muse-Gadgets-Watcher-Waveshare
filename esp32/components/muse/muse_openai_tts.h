// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* An independent cloud reader. No microphone input is sent to this service.
 * PCM is mono 24 kHz, signed 16-bit, consumed by the existing voice pipeline. */
bool muse_openai_tts_init(void);
uint32_t muse_openai_tts_start(const char *text);
void muse_openai_tts_cancel(void);
size_t muse_openai_tts_read(uint32_t ticket, int16_t *pcm, size_t frames, bool *done, bool *failed);

#ifdef __cplusplus
}
#endif

// SPDX-License-Identifier: Apache-2.0
/* Prefer smooth Traditional Chinese glyphs, preserving the previous CJK
 * coverage when a character is outside the common Big5 subset. */
#include "lvgl.h"

LV_FONT_DECLARE(muse_font_cjk_tc_primary_16)
LV_FONT_DECLARE(muse_font_cjk_tc_legacy_16)

#define LEGACY_GLYPH (UINT32_C(1) << 31)

static bool glyph(const lv_font_t *font, lv_font_glyph_dsc_t *dsc,
                  uint32_t letter, uint32_t next)
{
    (void)font;
    if (muse_font_cjk_tc_primary_16.get_glyph_dsc(&muse_font_cjk_tc_primary_16, dsc, letter, next)) {
        return true;
    }
    if (muse_font_cjk_tc_legacy_16.get_glyph_dsc(&muse_font_cjk_tc_legacy_16, dsc, letter, next)) {
        dsc->gid.index |= LEGACY_GLYPH;
        return true;
    }
    return false;
}

static const void *bitmap(lv_font_glyph_dsc_t *dsc, lv_draw_buf_t *buf)
{
    lv_font_glyph_dsc_t actual = *dsc;
    const lv_font_t *source = (actual.gid.index & LEGACY_GLYPH)
                                 ? &muse_font_cjk_tc_legacy_16 : &muse_font_cjk_tc_primary_16;
    actual.gid.index &= ~LEGACY_GLYPH;
    actual.resolved_font = source;
    return source->get_glyph_bitmap(&actual, buf);
}

const lv_font_t muse_font_cjk_noto_tc_16 = {
    .get_glyph_dsc = glyph,
    .get_glyph_bitmap = bitmap,
    .line_height = 31,
    .base_line = 9,
    .static_bitmap = 1,
    .underline_position = -2,
    .underline_thickness = 1,
};

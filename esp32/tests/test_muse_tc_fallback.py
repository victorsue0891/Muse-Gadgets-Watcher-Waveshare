"""Noto TC preference and legacy CJK glyph/bitmap dispatch."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_sanitizers import sanitizer_flags

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / 'components/muse/fonts'


class TraditionalChineseFallback(unittest.TestCase):
    def test_repertoire_keeps_common_and_uncommon_characters(self):
        def have(name):
            return {int(x, 16) for x in re.findall(r'/\* U\+([0-9A-F]+) ', (FONTS / name).read_text(encoding='utf-8'))}
        primary = have('muse_font_cjk_tc_primary_16.c')
        legacy = have('muse_font_cjk_tc_legacy_16.c')
        self.assertTrue(set(map(ord, '臺灣繁體中文')) <= primary)
        self.assertNotIn(ord('龘'), primary)
        self.assertIn(ord('龘'), legacy)
        self.assertTrue(set(range(0x4e00, 0xa000)) <= primary | legacy)

    def test_glyph_dispatch_and_bitmap_font_are_consistent(self):
        header = r'''
#include <stdbool.h>
#include <stdint.h>
typedef struct font lv_font_t;
typedef struct { const lv_font_t *resolved_font; union { uint32_t index; } gid; } lv_font_glyph_dsc_t;
typedef struct { int unused; } lv_draw_buf_t;
struct font {
    bool (*get_glyph_dsc)(const lv_font_t *, lv_font_glyph_dsc_t *, uint32_t, uint32_t);
    const void *(*get_glyph_bitmap)(lv_font_glyph_dsc_t *, lv_draw_buf_t *);
    int line_height, base_line, static_bitmap, underline_position, underline_thickness;
};
#define LV_FONT_DECLARE(name) extern const lv_font_t name;
'''
        harness = r'''
#include <assert.h>
#include "lvgl.h"
LV_FONT_DECLARE(muse_font_cjk_noto_tc_16)
LV_FONT_DECLARE(muse_font_cjk_tc_primary_16)
LV_FONT_DECLARE(muse_font_cjk_tc_legacy_16)
static const char primary_bits[] = "primary", legacy_bits[] = "legacy";
static bool primary(const lv_font_t *f, lv_font_glyph_dsc_t *g, uint32_t cp, uint32_t next) {
    (void)f; (void)next; if (cp != 0x81fa) return false; g->gid.index=11; return true;
}
static bool legacy(const lv_font_t *f, lv_font_glyph_dsc_t *g, uint32_t cp, uint32_t next) {
    (void)f; (void)next; if (cp != 0x9f98 && cp != 0x81fa) return false; g->gid.index=33; return true;
}
static const void *bits(lv_font_glyph_dsc_t *g, lv_draw_buf_t *buf) {
    (void)buf;
    if (g->resolved_font == &muse_font_cjk_tc_primary_16) { assert(g->gid.index==11); return primary_bits; }
    assert(g->resolved_font == &muse_font_cjk_tc_legacy_16 && g->gid.index==33); return legacy_bits;
}
const lv_font_t muse_font_cjk_tc_primary_16 = {.get_glyph_dsc=primary,.get_glyph_bitmap=bits};
const lv_font_t muse_font_cjk_tc_legacy_16 = {.get_glyph_dsc=legacy,.get_glyph_bitmap=bits};
int main(void) {
    const lv_font_t *f=&muse_font_cjk_noto_tc_16;
    lv_font_glyph_dsc_t g={0};
    assert(f->get_glyph_dsc(f,&g,0x81fa,0)); g.resolved_font=f;
    assert(g.gid.index==11 && f->get_glyph_bitmap(&g,0)==primary_bits);
    assert(f->get_glyph_dsc(f,&g,0x9f98,0)); g.resolved_font=f;
    uint32_t tagged=g.gid.index;
    assert((tagged>>31)==1 && f->get_glyph_bitmap(&g,0)==legacy_bits && g.gid.index==tagged);
    assert(!f->get_glyph_dsc(f,&g,'A',0));
    assert(!f->get_glyph_dsc(f,&g,0x10ffff,0));
}
'''
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / 'lvgl.h').write_text(header)
            (tmp / 'test.c').write_text(harness)
            exe = str(tmp / 'font-test')
            subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-Wall', '-Wextra', '-Werror',
                            *sanitizer_flags(), '-I', str(tmp), str(tmp / 'test.c'),
                            str(FONTS / 'muse_font_cjk_tc_fallback_16.c'), '-o', exe], check=True)
            subprocess.run([exe], check=True)

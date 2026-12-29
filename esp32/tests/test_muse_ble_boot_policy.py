"""Exercise the real paired-boot BLE branch without allocating a controller."""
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


class MuseBleBootPolicy(unittest.TestCase):
    def test_wifi_and_ble_audio_profiles_and_explicit_phone_setup(self):
        source = (ROOT / "main/app.c").read_text(encoding="utf-8")
        start = source.index("#if CONFIG_MUSE_ENABLED && CONFIG_SPIRAM && !CONFIG_MUSE_BOARD_CROWPANEL_ADVANCE_43")
        lines, depth = [], 0
        for line in source[start:].splitlines(keepends=True):
            lines.append(line)
            if re.match(r"\s*#if(?:\s|def\b|ndef\b)", line):
                depth += 1
            elif re.match(r"\s*#endif\b", line):
                depth -= 1
                if depth == 0:
                    break
        self.assertEqual(depth, 0)
        branch = "".join(lines)
        start = source.index("void app_ble_companion_set(bool advertise)")
        companion = source[start:source.index("\n}", start) + 2]
        flags = dict(CONFIG_MUSE_ENABLED=1, CONFIG_SPIRAM=1,
                     CONFIG_MUSE_BOARD_CROWPANEL_ADVANCE_43=0,
                     CONFIG_MUSE_BOARD_WAVESHARE_S3_175=0,
                     CONFIG_MUSE_BOARD_WAVESHARE_S3_175C=0,
                     CONFIG_MUSE_BOARD_SENSECAP_WATCHER=0,
                     CONFIG_MUSE_BOARD_WXM_WG1200=0,
                     CONFIG_MUSE_GADGET_BLE_AUDIO=0)
        cases = [
            ("watcher_wifi", dict(CONFIG_MUSE_BOARD_SENSECAP_WATCHER=1), False, 0),
            ("watcher_ble_audio", dict(CONFIG_MUSE_BOARD_SENSECAP_WATCHER=1,
                                       CONFIG_MUSE_GADGET_BLE_AUDIO=1), False, 1),
            ("waveshare_wifi", dict(CONFIG_MUSE_BOARD_WAVESHARE_S3_175C=1), False, 0),
            ("waveshare_ble_audio", dict(CONFIG_MUSE_BOARD_WAVESHARE_S3_175C=1,
                                         CONFIG_MUSE_GADGET_BLE_AUDIO=1), False, 1),
            ("other_muse", {}, False, 1),
            ("crowpanel", dict(CONFIG_MUSE_BOARD_CROWPANEL_ADVANCE_43=1,
                                CONFIG_MUSE_GADGET_BLE_AUDIO=1), False, 0),
            ("wg1200_off", dict(CONFIG_MUSE_BOARD_WXM_WG1200=1), False, 0),
            ("wg1200_on", dict(CONFIG_MUSE_BOARD_WXM_WG1200=1), True, 1),
            ("without_psram", dict(CONFIG_SPIRAM=0), False, 0),
        ]
        chunks = ["""#include <assert.h>
#include <stdbool.h>
static int starts;
static bool phone_on, advertising;
static void start_ble_setup_server_if_needed(void) { ++starts; }
static bool muse_settings_ble_on(void) { return phone_on; }
static bool config_setup_complete(void) { return true; }
static void ble_server_set_companion_advertising(bool on) { advertising = on; }
static void ui_set_ble(const char *state) { (void)state; }
""", companion]
        for name, overrides, phone_on, expected in cases:
            values = {**flags, **overrides}
            chunks += ["\n".join(f"#define {key} {value}" for key, value in values.items()),
                       f"\nstatic void {name}(void) {{ starts=0; phone_on={int(phone_on)};\n",
                       branch, f"\nassert(starts=={expected});\n}}\n",
                       "\n".join(f"#undef {key}" for key in flags)]
        chunks += ["\nint main(void) {\n", "\n".join(name + "();" for name, *_ in cases),
                   """
starts=0;
app_ble_companion_set(true);
assert(starts==1 && advertising);
app_ble_companion_set(false);
assert(starts==1 && !advertising);
return 0;
}
"""]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            cfile = path / "boot_ble.c"
            cfile.write_text("\n".join(chunks), encoding="utf-8")
            binary = path / ("boot_ble.exe" if os.name == "nt" else "boot_ble")
            command = [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra",
                       "-Werror", *sanitizer_flags(), str(cfile), "-o", str(binary)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            ran = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)

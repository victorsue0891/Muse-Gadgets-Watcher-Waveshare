"""Run the production legacy migration against a fault-injecting config store."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_sanitizers import sanitizer_flags

ROOT = Path(__file__).resolve().parents[1]


class LegacySetupTest(unittest.TestCase):
    def test_upgrade_and_interrupted_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / ("migration.exe" if os.name == "nt" else "migration")
            command = [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra",
                       *sanitizer_flags(), "-g"]
            for include in ("tests/identity_fakes", "tests/link_fakes", "main"):
                command += ["-I", str(ROOT / include)]
            command += [str(ROOT / "tests/legacy_setup_harness.c"),
                        str(ROOT / "main/legacy_setup.c"), "-o", str(exe)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            ran = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)

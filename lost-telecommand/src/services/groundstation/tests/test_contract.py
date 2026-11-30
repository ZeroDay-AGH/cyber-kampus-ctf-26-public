#!/usr/bin/env python3
"""Public-tool contract checks that do not require QEMU."""

import ast
import importlib.util
from pathlib import Path
import stat
import subprocess
import unittest

GS_DIR = Path(__file__).resolve().parents[1] / "src"
GROUNDSTATION_SOURCE = GS_DIR / "groundstation.py"
# The standalone reset.sh script was removed; run.sh --stop replaces it.
CHALLENGE_ROOT = Path(__file__).resolve().parents[3]


def load_groundstation():
    spec = importlib.util.spec_from_file_location("groundstation", GROUNDSTATION_SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GS = load_groundstation()


class PublicSourceContractTests(unittest.TestCase):
    def test_standard_library_only(self):
        source = GROUNDSTATION_SOURCE.read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 8))
        allowed = {
            "argparse", "os", "re", "select", "socket", "sys", "threading", "time",
        }
        imported = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".", 1)[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        self.assertEqual(imported, allowed)

    def test_transport_only(self):
        source = GROUNDSTATION_SOURCE.read_text(encoding="utf-8").lower()
        for marker in (
            "crc", "hmac", "diagnostic", "local_proof_ok", "derive",
            "0xd7", "a5c31f27", "flag{", "urllib",
        ):
            self.assertNotIn(marker, source, marker)

    def test_captured_frames(self):
        self.assertEqual(
            GS.CAPTURED_STATUS,
            bytes.fromhex("D3 91 10 03 57 00 00 01 10 5B B3"),
        )
        self.assertEqual(
            GS.CAPTURED_PROBE,
            bytes.fromhex("D3 91 10 03 57 42 42 01 42 D1 3D"),
        )

    def test_shell_scripts(self):
        path = GS_DIR / "run.sh"
        subprocess.run(["bash", "-n", str(path)], check=True)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755, path.name)
        self.assertFalse((GS_DIR / "debug.sh").exists())
        # reset.sh was removed; run.sh --stop replaces it.
        self.assertFalse((GS_DIR / "reset.sh").exists())
        self.assertFalse((CHALLENGE_ROOT / "reset.sh").exists())
        run = (GS_DIR / "run.sh").read_text(encoding="utf-8")
        for argument in (
            "mps2-an385", "cortex-m3", "-accel", "tcg", "43210",
            "--debug", "--gdb-port", "--uart-port", "--stop",
            '-gdb "tcp:127.0.0.1:$GDB_PORT"',
        ):
            self.assertIn(argument, run)
        help_proc = subprocess.run(
            ["bash", str(GS_DIR / "run.sh"), "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("--debug", help_proc.stdout)


class GroundStationUtilityTests(unittest.TestCase):
    def test_hex_normalization(self):
        payload, compact = GS.normalize_hex("d3 91 00 Ff")
        self.assertEqual(payload, bytes((0xD3, 0x91, 0x00, 0xFF)))
        self.assertEqual(compact, "D39100FF")
        for bad in ("", "0", "AA 0", "GG"):
            with self.assertRaises(ValueError, msg=bad):
                GS.normalize_hex(bad)


if __name__ == "__main__":
    unittest.main()

"""Entrypoint checks that do not require firmware or QEMU."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]


class EntrypointTests(unittest.TestCase):
    def test_startup_from_another_directory_reports_configuration_error(self):
        environment = dict(os.environ)
        environment.update(
            CTF_FLAG="",
            PYTHON=sys.executable,
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONPATH="",
        )
        with tempfile.TemporaryDirectory() as working_directory:
            result = subprocess.run(
                ["bash", str(ROOT / "runtime" / "entrypoint.sh")],
                cwd=working_directory,
                env=environment,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("verifier: CTF_FLAG is required", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

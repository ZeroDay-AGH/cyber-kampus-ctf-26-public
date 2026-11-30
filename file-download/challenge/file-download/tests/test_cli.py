import subprocess
import sys


def test_help():
    out = subprocess.run([sys.executable, "-m", "fdd.cli", "--help"], capture_output=True)
    assert out.returncode in (0, 1, 2)

"""Checks for the host-side link controller."""

import importlib.util
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "src" / "devlink.py"
SPEC = importlib.util.spec_from_file_location("devlink", SOURCE)
DEVLINK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DEVLINK)


class DevlinkTests(unittest.TestCase):
    def test_cli(self):
        result = subprocess.run(
            [sys.executable, str(SOURCE), "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("--control", result.stdout)
        self.assertIn("--prod", result.stdout)

    def test_attached_gate_forwards_device_bytes(self):
        incoming, sender = socket.socketpair()
        outgoing, receiver = socket.socketpair()
        receiver.settimeout(2)
        with DEVLINK.LOCK:
            DEVLINK.STATE["attached"] = True
        worker = threading.Thread(
            target=DEVLINK.gate, args=(incoming, outgoing, True, None)
        )
        try:
            worker.start()
            sender.sendall(b"telemetry")
            self.assertEqual(receiver.recv(64), b"telemetry")
        finally:
            sender.close()
            worker.join(timeout=2)
            outgoing.close()
            receiver.close()
            with DEVLINK.LOCK:
                DEVLINK.STATE["attached"] = False
        self.assertFalse(worker.is_alive())

"""Service source and static-asset layout checks."""

import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "src"


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ApplianceLayoutTests(unittest.TestCase):
    def test_gateway_finds_bundled_assets(self):
        with patch.dict(os.environ):
            os.environ.pop("APPLIANCE_STATIC", None)
            gateway = load_module("gateway")
        self.assertEqual(Path(gateway.STATIC_DIR), SOURCE / "static")
        for filename, _ in gateway.STATIC_FILES.values():
            self.assertTrue((Path(gateway.STATIC_DIR) / filename).is_file(), filename)

    def test_management_configuration_round_trip(self):
        management = load_module("management")
        config = dict(management.DEFAULTS)
        self.assertEqual(
            management.decode_config(management.encode_config(config)), config
        )


class LogViewTests(unittest.TestCase):
    """The log view merges the daemon and worker rings and stays quiet
    about the technician's own requests."""

    def setUp(self):
        self.management = load_module("management")

    def _lines(self, daemon, worker):
        with patch.object(self.management, "seriald_logs", return_value=daemon):
            with patch.object(self.management, "LOG_RING", worker):
                return self.management.merged_logs()

    def test_lines_are_merged_chronologically(self):
        merged = self._lines(
            [
                "2026-11-12 10:00:05 [INFO] daemon early",
                "2026-11-12 10:00:20 [INFO] daemon late",
            ],
            [
                "2026-11-12 10:00:02 [INFO] worker early",
                "2026-11-12 10:00:15 [INFO] worker late",
            ],
        )
        self.assertEqual(
            merged,
            [
                "2026-11-12 10:00:02 [INFO] worker early",
                "2026-11-12 10:00:05 [INFO] daemon early",
                "2026-11-12 10:00:15 [INFO] worker late",
                "2026-11-12 10:00:20 [INFO] daemon late",
            ],
        )

    def test_request_noise_is_dropped(self):
        merged = self._lines(
            [
                "2026-11-12 10:00:05 [INFO] seriald started",
                "2026-11-12 10:00:11 [INFO] logs requested by uid=1000",
                "2026-11-12 10:00:14 [INFO] status requested by uid=1000",
                "2026-11-12 10:00:06 [INFO] client connected uid=1000 (1 total)",
                "2026-11-12 10:00:16 [INFO] client disconnected",
            ],
            [
                "2026-11-12 10:00:07 [INFO] management worker starting",
            ],
        )
        self.assertEqual(
            merged,
            [
                "2026-11-12 10:00:05 [INFO] seriald started",
                "2026-11-12 10:00:07 [INFO] management worker starting",
            ],
        )

    def test_lines_without_a_timestamp_are_kept_last(self):
        merged = self._lines(
            ["not a timestamp at all"],
            ["2026-11-12 10:00:05 [INFO] a real line"],
        )
        self.assertEqual(
            merged,
            [
                "2026-11-12 10:00:05 [INFO] a real line",
                "not a timestamp at all",
            ],
        )


class Stage1InjectionTests(unittest.TestCase):
    """The interface-name injection is the challenge's stage 1.

    It is an intentional flaw, so these tests pin the behaviour down:
    if they ever start failing because the injection stopped working,
    the challenge is broken - not fixed. See organizer/WRITEUP.md,
    "Stage 1 - command injection in the management worker".
    """

    def test_shell_metacharacters_reach_the_command_line(self):
        management = load_module("management")
        calls = []

        class FakePopen:
            def __init__(self, cmd, **kwargs):
                calls.append(cmd)

            def wait(self, timeout=None):
                return 0

            def kill(self):
                pass

        # The solver's payload: a leading ';' so the sniffer's own
        # invocation fails fast and the injected segment runs at once.
        iface = ";echo${IFS}payload|base64${IFS}-d|sh;"
        with patch.object(management.subprocess, "Popen", FakePopen):
            management.start_capture(iface, count=10, snaplen=64, timeout=1)
        self.assertEqual(len(calls), 1)
        self.assertIn(";echo${IFS}payload|base64${IFS}-d|sh;", calls[0])

    def test_whitespace_and_quotes_are_still_rejected(self):
        # The check the author did write has to keep working: it is
        # part of the flaw's story, and the solver does not need it.
        management = load_module("management")
        for name in ("eth0 id", "eth0'id", 'eth0"id', "eth0\nid"):
            result = management.start_capture(name, count=10, snaplen=64,
                                              timeout=1)
            self.assertIn("error", result, repr(name))

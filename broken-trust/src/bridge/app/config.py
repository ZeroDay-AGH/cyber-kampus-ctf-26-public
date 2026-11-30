# AERO-02 — konfiguracja bridge'a (zmienne srodowiskowe).
"""Konfiguracja serwera AERO-02 bridge (env)."""

import os
import math


class Config(object):
    """Parametry bridge'a; domyslne wartosci zgodne ze specyfikacja."""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.host = env.get("BRIDGE_HOST", "0.0.0.0")
        self.port = int(env.get("BRIDGE_PORT", "7332"))
        self.flag_file = env.get("FLAG_FILE", "/run/secrets/flag")
        self.firmware = env.get("FIRMWARE", "/app/firmware/chall")
        self.qemu_bin = env.get("QEMU_BIN", "qemu-system-arm")
        self.max_sessions = int(env.get("MAX_SESSIONS", "16"))
        self.idle_timeout = float(env.get("IDLE_TIMEOUT", "180"))
        self.hard_timeout = float(env.get("HARD_TIMEOUT", "900"))
        self.max_line_hex = int(env.get("MAX_LINE_HEX", "1088"))
        self.bad_lines_limit = int(env.get("BAD_LINES_LIMIT", "16"))

        if (not 1 <= self.port <= 65535 or not 1 <= self.max_sessions <= 128
                or not 1 <= self.bad_lines_limit <= 256
                or not 544 <= self.max_line_hex <= 4096
                or not all(math.isfinite(t) and 0 < t <= 86400
                           for t in (self.idle_timeout,self.hard_timeout))):
            raise ValueError('invalid bridge configuration')

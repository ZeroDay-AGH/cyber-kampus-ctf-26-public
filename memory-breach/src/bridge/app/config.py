# AERO-03 — konfiguracja bridge'a (zmienne srodowiskowe).
"""Konfiguracja serwera AERO-03 bridge (env) — patrz takez docker-compose.yaml.

Wszystkie limity sa walidowane przy starcie (Config.validate).
"""

import os


class ConfigError(RuntimeError):
    """Niepoprawna konfiguracja."""


def _get_int(env, name, default, lo, hi):
    try:
        v = int(env.get(name, str(default)))
    except ValueError:
        raise ConfigError("%s musi byc liczba calkowita" % name)
    if not lo <= v <= hi:
        raise ConfigError("%s poza zakresem [%d, %d]" % (name, lo, hi))
    return v


def _get_float(env, name, default, lo, hi):
    try:
        v = float(env.get(name, str(default)))
    except ValueError:
        raise ConfigError("%s musi byc liczba" % name)
    if not lo <= v <= hi:
        raise ConfigError("%s poza zakresem [%g, %g]" % (name, lo, hi))
    return v


class Config(object):
    """Parametry bridge'a; domyslne wartosci zgodne ze specyfikacja."""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.host = env.get("BRIDGE_HOST", "0.0.0.0")
        self.port = _get_int(env, "BRIDGE_PORT", 7333, 1, 65535)
        self.flag_file = env.get("FLAG_FILE", "/run/secrets/flag")
        self.firmware = env.get("FIRMWARE", "/app/firmware/chall")
        self.qemu_bin = env.get("QEMU_BIN", "qemu-system-arm")
        # --- limity przyjecia ---
        self.max_connections = _get_int(env, "MAX_CONNECTIONS", 32, 1, 4096)
        self.max_conns_per_ip = _get_int(env, "MAX_CONNS_PER_IP", 4, 1, 1024)
        self.max_qemus = _get_int(env, "MAX_QEMUS", 16, 1, 256)
        self.max_qemus_per_ip = _get_int(env, "MAX_QEMUS_PER_IP", 4, 1, 256)
        # --- czestotliwosc startow QEMU (token bucket, czas monotoniczny) ---
        self.qemu_start_rate = _get_float(env, "QEMU_START_RATE", 2.0,
                                          0.1, 1000.0)   # starty/s globalnie
        self.qemu_start_burst = _get_float(env, "QEMU_START_BURST", 4.0,
                                          1.0, 100.0)     # globalny burst
        self.qemu_start_rate_per_ip = _get_float(
            env, "QEMU_START_RATE_PER_IP", 1.0, 0.1, 1000.0)
        self.qemu_start_burst_per_ip = _get_float(
            env, "QEMU_START_BURST_PER_IP", 2.0, 1.0, 100.0)
        # --- klienti powolni ---
        self.first_line_timeout = _get_float(env, "FIRST_LINE_TIMEOUT", 20.0,
                                            1.0, 300.0)   # absolutny, 1 linia
        self.max_line_hex = _get_int(env, "MAX_LINE_HEX", 1088, 16, 8192)
        self.bad_lines_limit = _get_int(env, "BAD_LINES_LIMIT", 16, 1, 1024)
        self.idle_timeout = _get_float(env, "IDLE_TIMEOUT", 180.0, 1.0, 3600.0)
        self.hard_timeout = _get_float(env, "HARD_TIMEOUT", 900.0, 5.0, 86400.0)
        self.drain_timeout = _get_float(env, "DRAIN_TIMEOUT", 10.0, 1.0, 60.0)
        self.qemu_start_wait = _get_float(env, "QEMU_START_WAIT", 10.0,
                                         1.0, 60.0)      # czas na start QEMU

    def validate(self):
        """Spójnosc konfiguracji przy starcie."""
        if self.max_qemus > self.max_connections:
            raise ConfigError("MAX_QEMUS nie moze przewyzszac MAX_CONNECTIONS")
        if self.max_qemus_per_ip > self.max_qemus:
            raise ConfigError("MAX_QEMUS_PER_IP > MAX_QEMUS")
        if self.max_conns_per_ip > self.max_connections:
            raise ConfigError("MAX_CONNS_PER_IP > MAX_CONNECTIONS")
        if self.first_line_timeout >= self.hard_timeout:
            raise ConfigError("FIRST_LINE_TIMEOUT >= HARD_TIMEOUT")
        if self.idle_timeout >= self.hard_timeout:
            raise ConfigError("IDLE_TIMEOUT >= HARD_TIMEOUT")
        return self

# AERO-03 — limity zasobow bridge'a (polaczenia, instancje QEMU, starty).
"""Komplementarne ograniczenia anty-DoS (warstwa aplikacyjna).

- CONNECTIONS: globalny limit AKCEPTOWANYCH polaczen TCP (przed QEMU),
- QEMU: globalny limit instancji QEMU (lacznie startujace/stopowane),
- PER_IP: limit polaczen i instancji na adres IP (NAT = wspolny limit),
- RATE: globalny i per-IP limit czestotliwosci STARTOW QEMU (token bucket,
  czas monotoniczny, maly burst),
- slownik limitera jest przycinany (stare wpisy per-IP usuwane),
- rezerwacja PRZED kosztowna operacja; zwalnianie idempotentne.

Zakres: aplikacyjne zabezpieczenie przed masowym otwieraniem polaczen i
wymuszaniem startow emulatora. NIE jest to ochrona przed dowolnym
sieciozym DDoS wolumetrycznym (ta lezy po stronie infrastruktury).
"""

import asyncio
import time


class BusyError(RuntimeError):
    """Odrzucenie polaczenia/operacji z powodu limitow."""


class _TokenBucket(object):
    """Token bucket na czasie monotonicznym (bez blokowania)."""

    def __init__(self, rate_per_s, burst):
        self.rate = float(rate_per_s)
        self.burst = float(burst)
        self._tokens = float(burst)
        self._last = time.monotonic()

    def refill(self, now):
        self._tokens = min(self.burst,
                            self._tokens + (now - self._last) * self.rate)
        self._last = now

    def take(self):
        now = time.monotonic()
        self.refill(now)
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False


class Limits(object):
    """Wszystkie limity bridge'a (konfigurowalne env — patrz config.py).

    Liczniki sa rezerwowane PRZED kosztowna operacja i zwalniane
    DOKLADNIE RAZ (metody release sa idempotentne wobec podwójnego
    zwolnienia przez ten sam ticket).
    """

    MAX_RATE_IPS = 1024

    def __init__(self, cfg):
        self._lock = asyncio.Lock()
        self._conns = 0                 # aktywne polaczenia TCP (global)
        self._qemus = 0                 # instancje QEMU (start/stop/zywe)
        self._conns_ip = {}             # ip -> licznik polaczen
        self._qemus_ip = {}              # ip -> licznik instancji
        self._conn_tickets = {}          # unikalny ticket -> wlasciciel IP
        self._qemu_tickets = {}
        self._rate_global = _TokenBucket(cfg.qemu_start_rate,
                                         cfg.qemu_start_burst)
        self._rate_ip = {}               # ip -> _TokenBucket (per-IP)
        self._cfg = cfg

    def _prune(self):
        """Usuwaj tylko nieaktywne, w pelni odnowione buckety.

        Usuniecie zuzytego bucketu pozwoliloby ponownie uzyskac caly burst.
        Przy pelnej tabeli odrzucamy nowe IP zamiast resetowac ich historie.
        Liczniki polaczen/QEMU usuwane sa juz przez release_*.
        """
        now = time.monotonic()
        for ip, bucket in list(self._rate_ip.items()):
            bucket.refill(now)
            if (bucket._tokens >= bucket.burst
                    and ip not in self._conns_ip and ip not in self._qemus_ip):
                del self._rate_ip[ip]

    # --- polaczenia TCP ---

    async def acquire_conn(self, ip):
        """Rezerwuje slot polaczenia (global + per-IP). BusyError przy braku."""
        async with self._lock:
            cfg = self._cfg
            if self._conns >= cfg.max_connections:
                raise BusyError("GLOBAL_CONNECTIONS")
            if self._conns_ip.get(ip, 0) >= cfg.max_conns_per_ip:
                raise BusyError("PER_IP_CONNECTIONS")
            self._conns += 1
            self._conns_ip[ip] = self._conns_ip.get(ip, 0) + 1
            ticket = object()
            self._conn_tickets[ticket] = ip
            return ticket

    async def release_conn(self, ip, ticket):
        """Zwalnia slot polaczenia (idempotentne wobec podwojnego uzycia)."""
        async with self._lock:
            if self._conn_tickets.get(ticket) != ip:
                return
            del self._conn_tickets[ticket]
            self._conns -= 1
            n = self._conns_ip.get(ip, 0) - 1
            if n <= 0:
                self._conns_ip.pop(ip, None)
            else:
                self._conns_ip[ip] = n

    # --- instancje QEMU ---

    async def acquire_qemu(self, ip):
        """Rezerwuje slot instancji QEMU (global + per-IP) + passaz startu."""
        async with self._lock:
            cfg = self._cfg
            if self._qemus >= cfg.max_qemus:
                raise BusyError("GLOBAL_QEMU")
            if self._qemus_ip.get(ip, 0) >= cfg.max_qemus_per_ip:
                raise BusyError("PER_IP_QEMU")
            self._qemus += 1
            self._qemus_ip[ip] = self._qemus_ip.get(ip, 0) + 1
            ticket = object()
            self._qemu_tickets[ticket] = ip
            return ticket

    async def release_qemu(self, ip, ticket):
        """Zwalnia slot instancji (idempotentne)."""
        async with self._lock:
            if self._qemu_tickets.get(ticket) != ip:
                return
            del self._qemu_tickets[ticket]
            self._qemus -= 1
            n = self._qemus_ip.get(ip, 0) - 1
            if n <= 0:
                self._qemus_ip.pop(ip, None)
            else:
                self._qemus_ip[ip] = n

    # --- czestotliwosc startow ---

    async def allow_qemu_start(self, ip):
        """Globalny i per-IP token na START QEMU (maly burst)."""
        async with self._lock:
            cfg = self._cfg
            self._prune()
            bucket = self._rate_ip.get(ip)
            if bucket is None:
                if len(self._rate_ip) >= self.MAX_RATE_IPS:
                    raise BusyError("RATE_IP_CAPACITY")
                bucket = _TokenBucket(cfg.qemu_start_rate_per_ip,
                                       cfg.qemu_start_burst_per_ip)
            now = time.monotonic()
            self._rate_global.refill(now)
            bucket.refill(now)
            if self._rate_global._tokens < 1.0:
                raise BusyError("RATE_GLOBAL")
            if bucket._tokens < 1.0:
                raise BusyError("RATE_PER_IP")
            # Oba tokeny pobierane atomowo; odrzucenie nie zuzywa zadnego.
            self._rate_global._tokens -= 1.0
            bucket._tokens -= 1.0
            self._rate_ip[ip] = bucket
            return "start"

    # --- sonda (testy) ---

    def snapshot(self):
        return {"connections": self._conns, "qemus": self._qemus,
                "conns_ip": dict(self._conns_ip),
                "qemus_ip": dict(self._qemus_ip)}

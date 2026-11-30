# AERO-03 — zarzadzanie instancja QEMU dla jednego polaczenia TCP.
"""QemuInstance: prywatny tmpdir + QEMU (mps2-an385) z DWOMA socketami
unix: uart0 (kanal uczestnika) i uart1 (kanal supervisorowy).

BEZ -gdb — serwer nigdy nie wystawia gdbstub.
Uwaga: QEMU tworzy kolejne chardevy dopiero po polaczeniu z poprzednimi
(wait=on) — najpierw polaczenie z uart0, potem pojawia sie socket uart1.

Cykl zycia: start() -> (laczenie z socketami) -> stop().
stop() ZAWSZE zamyka proces i usuwa katalog tymczasowy — takze przy
wyjatku. Zero zombie, zero porzuconych socketow.
"""

import atexit
import os
import shutil
import subprocess
import tempfile
import threading
import time

# Rejestr zywych instancji — gwarantuje zabicie QEMU takze przy SIGTERM
# (atexit nie obsluguje sygnalow zabijajacych bez handlera).
_ACTIVE = set()
_ACTIVE_LOCK = threading.Lock()


def stop_all():
    """Zatrzymuje wszystkie zywe instancje QEMU (idempotentne)."""
    with _ACTIVE_LOCK:
        instances = list(_ACTIVE)
    for inst in instances:
        try:
            inst.stop()
        except Exception:  # noqa: BLE001 — cleanup best-effort
            pass


atexit.register(stop_all)


class QemuInstance(object):
    """Jedna swieza instancja firmware w QEMU (bez gdbstub)."""

    def __init__(self, firmware, qemu_bin="qemu-system-arm",
                 machine="mps2-an385", prefix="aero03-bridge-"):
        self._firmware = firmware
        self._qemu_bin = qemu_bin
        self._machine = machine
        self._prefix = prefix
        self.process = None
        self.sock0_path = None
        self.sock1_path = None
        self._tmpdir = None
        self._lock = threading.RLock()
        self._stop_requested = threading.Event()

    def start(self, timeout=10.0):
        # Popen i stop musza byc serializowane: anulowanie Future nie
        # zatrzymuje watku executora. stop() najpierw ustawia Event,
        # a potem czeka na przypisanie i zatrzymuje utworzony proces.
        with self._lock:
            try:
                self._start(timeout)
            except BaseException:
                self.stop()
                raise

    def _start(self, timeout):
        if self._stop_requested.is_set():
            raise RuntimeError("start QEMU anulowany")
        if not os.path.isfile(self._firmware):
            raise RuntimeError("brak firmware: %s" % self._firmware)
        self._tmpdir = tempfile.mkdtemp(prefix=self._prefix)
        self.sock0_path = os.path.join(self._tmpdir, "uart0.sock")
        self.sock1_path = os.path.join(self._tmpdir, "uart1.sock")
        self.process = subprocess.Popen(
            [self._qemu_bin, "-M", self._machine,
             "-kernel", self._firmware,
             "-display", "none", "-monitor", "none", "-nic", "user,restrict=on",
             "-chardev",
             "socket,id=uart0,path=%s,server=on,wait=on" % self.sock0_path,
             "-serial", "chardev:uart0",
             "-chardev",
             "socket,id=uart1,path=%s,server=on,wait=on" % self.sock1_path,
             "-serial", "chardev:uart1",
             "-serial", "null", "-serial", "null", "-serial", "null",
             "-no-reboot"],
            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        with _ACTIVE_LOCK:
            _ACTIVE.add(self)
        self._wait_socket(self.sock0_path, timeout)

    def _wait_socket(self, path, timeout):
        deadline = time.monotonic() + timeout
        while True:
            if self._stop_requested.is_set():
                raise RuntimeError("start QEMU anulowany")
            if self.process.poll() is not None:
                raise RuntimeError("QEMU zakonczyl sie kodem %d"
                                   % self.process.returncode)
            if os.path.exists(path):
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("QEMU nie utworzyl socketu uart0 w %ss"
                                   % timeout)
            self._stop_requested.wait(0.05)

    def wait_sock1(self, timeout=10.0):
        """Czeka na socket uart1 (powstaje po polaczeniu z uart0)."""
        with self._lock:
            self._wait_socket(self.sock1_path, timeout)

    def request_stop(self):
        """Nieblokujace przerwanie oczekiwania na sockety w watku startu."""
        self._stop_requested.set()

    def stop(self):
        self.request_stop()
        with self._lock:
            if self.process is not None:
                if self.process.poll() is None:
                    try:
                        self.process.terminate()
                    except ProcessLookupError:
                        pass
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        self.process.kill()
                    except ProcessLookupError:
                        pass
                    self.process.wait(timeout=5)
                self.process = None
            if self._tmpdir is not None:
                shutil.rmtree(self._tmpdir)
                self._tmpdir = None
                self.sock0_path = None
                self.sock1_path = None
            with _ACTIVE_LOCK:
                _ACTIVE.discard(self)

#!/usr/bin/env python3
"""UART console for Lost Telecommand (local QEMU or remote verifier proxy)."""

import argparse
import os
import re
import select
import socket
import sys
import threading
import time

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 43210
CONNECT_TIMEOUT = 10.0

CAPTURED_STATUS = bytes.fromhex("D3 91 10 03 57 00 00 01 10 5B B3")
CAPTURED_PROBE = bytes.fromhex("D3 91 10 03 57 42 42 01 42 D1 3D")


class Display:
    def __init__(self):
        self._lock = threading.Lock()
        self._prompt = False

    def prompt(self):
        with self._lock:
            sys.stdout.write("gs> ")
            sys.stdout.flush()
            self._prompt = True

    def clear_prompt(self):
        with self._lock:
            self._prompt = False

    def line(self, text):
        with self._lock:
            if self._prompt:
                sys.stdout.write("\r")
            sys.stdout.write(text + "\n")
            if self._prompt:
                sys.stdout.write("gs> ")
            sys.stdout.flush()


class Uart:
    def __init__(self, display, host, port):
        self.display = display
        self.host = host
        self.port = port
        self.sock = None
        self.disconnected = threading.Event()
        self._closing = False
        self._lines = 0
        self._cond = threading.Condition()
        self._send_lock = threading.Lock()

    def connect(self, timeout=CONNECT_TIMEOUT):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            pid = os.environ.get("GROUNDSTATION_QEMU_PID")
            if pid and not _pid_alive(pid):
                raise RuntimeError("QEMU exited before console connection")
            try:
                self.sock = socket.create_connection(
                    (self.host, self.port),
                    timeout=min(0.25, max(deadline - time.monotonic(), 0.01)),
                )
                self.sock.settimeout(None)
                threading.Thread(target=self._recv, daemon=True).start()
                return
            except OSError as err:
                last = err
                time.sleep(0.05)
        raise RuntimeError(
            "could not connect to UART {}:{} within 10 seconds: {}".format(
                self.host, self.port, last
            )
        )

    def _recv(self):
        buf = bytearray()
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    self._drop("end of stream")
                    return
                buf.extend(chunk)
                while True:
                    i = buf.find(b"\n")
                    if i < 0:
                        break
                    line = bytes(buf[:i]).decode("ascii", "replace")
                    del buf[: i + 1]
                    self.display.line("[OBC] " + line)
                    with self._cond:
                        self._lines += 1
                        self._cond.notify_all()
        except OSError as err:
            self._drop(str(err))

    def _drop(self, detail):
        if self.disconnected.is_set():
            return
        self.disconnected.set()
        with self._cond:
            self._cond.notify_all()
        if not self._closing:
            self.display.line("[transport] UART disconnected: " + detail)

    def send(self, payload):
        if not payload:
            raise ValueError("payload must not be empty")
        if self.disconnected.is_set():
            raise RuntimeError("UART transport is disconnected")
        with self._send_lock:
            try:
                self.sock.sendall(payload)
            except OSError as err:
                self._drop(str(err))
                raise RuntimeError("UART send failed: " + str(err))

    def wait_lines(self, count, timeout):
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._lines < count and not self.disconnected.is_set():
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._cond.wait(left)
            return self._lines >= count

    def close(self):
        self._closing = True
        sock = self.sock
        self.sock = None
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()


def _pid_alive(text):
    try:
        pid = int(text, 10)
        os.kill(pid, 0)
        with open("/proc/{}/stat".format(pid), encoding="ascii") as fh:
            stat = fh.read()
    except (OSError, ValueError):
        return False
    end = stat.rfind(")")
    return end >= 0 and len(stat) > end + 2 and stat[end + 2] != "Z"


def normalize_hex(text):
    compact = text.replace(" ", "")
    if not compact or len(compact) % 2:
        raise ValueError("hex input must contain an even number of digits")
    if re.fullmatch(r"[0-9A-Fa-f]+", compact) is None:
        raise ValueError("hex input contains a non-hexadecimal character")
    return bytes.fromhex(compact), compact.upper()


def spaced_hex(payload):
    return " ".join("{:02X}".format(b) for b in payload)


def run_command(display, uart, line):
    parts = line.strip().split()
    if not parts:
        return False
    cmd = parts[0].lower()
    try:
        if cmd == "help" and len(parts) == 1:
            display.line("Commands: help, status, probe, raw HEX, quit")
        elif cmd == "status" and len(parts) == 1:
            display.line("TX " + spaced_hex(CAPTURED_STATUS))
            uart.send(CAPTURED_STATUS)
        elif cmd == "probe" and len(parts) == 1:
            display.line("TX " + spaced_hex(CAPTURED_PROBE))
            uart.send(CAPTURED_PROBE)
        elif cmd == "raw":
            if len(parts) < 2:
                raise ValueError("raw requires hexadecimal bytes")
            payload, _ = normalize_hex(line.strip()[3:].lstrip())
            display.line("TX " + spaced_hex(payload))
            uart.send(payload)
        elif cmd == "quit" and len(parts) == 1:
            return True
        else:
            display.line("error: invalid command or arguments; use help")
    except (RuntimeError, ValueError) as err:
        display.line("error: " + str(err))
    return False


def console(host, port):
    display = Display()
    uart = Uart(display, host, port)
    try:
        uart.connect()
    except RuntimeError as err:
        display.line("error: " + str(err))
        return 1

    boot = os.environ.get("GROUNDSTATION_BOOT_LINES")
    if boot is not None:
        try:
            count = int(boot, 10)
        except ValueError:
            display.line("error: invalid launcher readiness configuration")
            uart.close()
            return 1
        if count < 0 or not uart.wait_lines(count, 10.0):
            display.line("error: firmware startup output did not become ready")
            uart.close()
            return 1

    try:
        while not uart.disconnected.is_set():
            display.prompt()
            while not uart.disconnected.is_set():
                ready, _, _ = select.select([sys.stdin], [], [], 0.1)
                if not ready:
                    continue
                line = sys.stdin.readline()
                display.clear_prompt()
                if line == "":
                    return 0
                if run_command(display, uart, line):
                    return 0
                break
        return 1
    except KeyboardInterrupt:
        display.line("interrupted")
        return 130
    finally:
        uart.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lost Telecommand ground interface")
    sub = parser.add_subparsers(dest="command", required=True)
    console_parser = sub.add_parser("console")
    console_parser.add_argument("--host", default=DEFAULT_HOST)
    console_parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    if args.command == "console":
        return console(args.host, args.port)
    return 2


if __name__ == "__main__":
    sys.exit(main())

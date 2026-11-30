#!/usr/bin/env python3
"""Remote diagnostic console for Kestrel Recovery (Challenge-2).

TCP client for the challenge runtime UART. Speaks KD/1 binary uplink frames;
device replies with ASCII K3DIAG/1 lines. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import select
import socket
import struct
import sys
import threading
import time

DEFAULT_PORT = 43211
CONNECT_TIMEOUT = 10.0

KD_SYNC = b"KD"
KD_VERSION = 0x01
KD_CMD_STATUS = 0x01
KD_CMD_READ = 0x02
KD_CMD_WRITE_OPEN = 0x10
KD_CMD_WRITE_DATA = 0x11
KD_CMD_WRITE_COMMIT = 0x12
KD_CMD_WRITE_ABORT = 0x13
KD_CMD_REBOOT = 0x20

HEX_FIELD_RE = re.compile(r"\bHEX=([0-9A-Fa-f]+)\b")
OFF_FIELD_RE = re.compile(r"\bOFF=([0-9A-Fa-f]+)\b")

HELP_TEXT = (
    "Kestrel Recovery - remote diagnostic console (KD/1 protocol)",
    "",
    "Commands:",
    "  help                 Show this help text.",
    "  status               Request a status report from the OBC "
    "(version, build, mode, counters).",
    "  read OFF LEN         Read LEN bytes (1..256) from device memory at "
    "address OFF.",
    "                       OFF is hexadecimal (e.g. 0x08000000 or 08000000), "
    "LEN is decimal.",
    "  write-open OFF LEN   Begin a flash/memory write transaction targeting "
    "LEN bytes at OFF.",
    "  write-data HEX       Send the next chunk of write payload "
    "(1..256 bytes) as hex.",
    "                       Repeat until LEN bytes have been sent.",
    "  write-commit         Finalize the open write transaction and flush "
    "it to the device.",
    "  write-abort          Discard the open write transaction without "
    "committing it.",
    "  reboot               Request a device reboot. The link will drop "
    "during reset.",
    "  raw HEX              Send raw bytes over the UART without framing "
    "or CRC.",
    "  quit                 Close the console and disconnect.",
    "",
    "Examples:",
    "  read 0x08000000 256    Dump the first 256 bytes of flash.",
    "  write-open 0x08000000 8",
    "  write-data DEADBEEF 0102030405060708",
    "  write-commit",
)


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build_frame(cmd: int, body: bytes = b"") -> bytes:
    if len(body) > 256:
        raise ValueError("frame body longer than 256 bytes")
    head = struct.pack("<BBH", KD_VERSION, cmd & 0xFF, len(body))
    covered = head + body
    crc = crc16_ccitt_false(covered)
    return KD_SYNC + covered + struct.pack(">H", crc)


def normalize_hex(text: str) -> bytes:
    compact = text.replace(" ", "")
    if not compact or len(compact) % 2:
        raise ValueError("hex input must contain an even number of digits")
    if re.fullmatch(r"[0-9A-Fa-f]+", compact) is None:
        raise ValueError("hex input contains a non-hexadecimal character")
    return bytes.fromhex(compact)


def spaced_hex(payload: bytes) -> str:
    return " ".join("{:02X}".format(b) for b in payload)


def format_xxd(offset: int, data: bytes) -> str:
    """Classic xxd-style dump: absolute offset, 16-byte rows, ASCII gutter."""
    lines: list[str] = []
    for row in range(0, len(data), 16):
        chunk = data[row : row + 16]
        hex_parts: list[str] = []
        for i in range(0, len(chunk), 2):
            pair = chunk[i : i + 2]
            hex_parts.append(pair.hex())
        hex_body = " ".join(hex_parts)
        # Pad to width of eight groups ("xxxx " * 8) minus trailing space.
        hex_body = f"{hex_body:<39}"
        ascii_body = "".join(
            chr(b) if 32 <= b < 127 else "." for b in chunk
        )
        lines.append(f"{offset + row:08x}: {hex_body} {ascii_body}")
    return "\n".join(lines)


class Display:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._prompt = False

    def prompt(self) -> None:
        with self._lock:
            sys.stdout.write("gs> ")
            sys.stdout.flush()
            self._prompt = True

    def clear_prompt(self) -> None:
        with self._lock:
            self._prompt = False

    def line(self, text: str) -> None:
        with self._lock:
            if self._prompt:
                sys.stdout.write("\r")
            sys.stdout.write(text + "\n")
            if self._prompt:
                sys.stdout.write("gs> ")
            sys.stdout.flush()


class Uart:
    def __init__(self, display: Display, host: str, port: int) -> None:
        self.display = display
        self.host = host
        self.port = port
        self.sock: socket.socket | None = None
        self.disconnected = threading.Event()
        self._closing = False
        self._send_lock = threading.Lock()
        self._lines: list[str] = []
        self._cond = threading.Condition()

    def connect(self, timeout: float = CONNECT_TIMEOUT) -> None:
        deadline = time.monotonic() + timeout
        last: OSError | None = None
        while time.monotonic() < deadline:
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

    def _recv(self) -> None:
        assert self.sock is not None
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
                        self._lines.append(line)
                        self._cond.notify_all()
        except OSError as err:
            self._drop(str(err))

    def _drop(self, detail: str) -> None:
        if self.disconnected.is_set():
            return
        self.disconnected.set()
        with self._cond:
            self._cond.notify_all()
        if not self._closing:
            self.display.line("[transport] UART disconnected: " + detail)

    def send(self, payload: bytes) -> None:
        if not payload:
            raise ValueError("payload must not be empty")
        if self.disconnected.is_set():
            raise RuntimeError("UART transport is disconnected")
        assert self.sock is not None
        with self._send_lock:
            try:
                self.sock.sendall(payload)
            except OSError as err:
                self._drop(str(err))
                raise RuntimeError("UART send failed: " + str(err)) from err

    def wait_line(self, needle: str, timeout: float = 5.0) -> str:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for idx, line in enumerate(self._lines):
                    if needle in line:
                        del self._lines[: idx + 1]
                        return line
                if self.disconnected.is_set():
                    raise RuntimeError("UART disconnected while waiting")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(f"timeout waiting for {needle!r}")
                self._cond.wait(left)

    def close(self) -> None:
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


def run_command(display: Display, uart: Uart, line: str) -> bool:
    parts = line.strip().split()
    if not parts:
        return False
    cmd = parts[0].lower()
    try:
        if cmd == "help" and len(parts) == 1:
            for text in HELP_TEXT:
                display.line(text)
        elif cmd == "status" and len(parts) == 1:
            frame = build_frame(KD_CMD_STATUS)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "read" and len(parts) == 3:
            off = int(parts[1], 16)
            length = int(parts[2], 0)
            if length < 1 or length > 256:
                raise ValueError("read length must be 1..256")
            # Wire len is u8; 0 means 256.
            wire_len = 0 if length == 256 else length
            body = struct.pack("<I", off & 0xFFFFFFFF) + bytes([wire_len])
            frame = build_frame(KD_CMD_READ, body)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
            reply = uart.wait_line("DATA=READ", timeout=5.0)
            hx = HEX_FIELD_RE.search(reply)
            off_m = OFF_FIELD_RE.search(reply)
            if hx is not None and off_m is not None:
                raw = bytes.fromhex(hx.group(1))
                base = int(off_m.group(1), 16)
                for dump_line in format_xxd(base, raw).splitlines():
                    display.line(dump_line)
        elif cmd == "write-open" and len(parts) == 3:
            off = int(parts[1], 16)
            length = int(parts[2], 0)
            if length < 1:
                raise ValueError("write-open length must be >= 1")
            body = struct.pack("<II", off & 0xFFFFFFFF, length & 0xFFFFFFFF)
            frame = build_frame(KD_CMD_WRITE_OPEN, body)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "write-data" and len(parts) >= 2:
            chunk = normalize_hex(line.strip()[len("write-data") :].lstrip())
            if not chunk or len(chunk) > 256:
                raise ValueError("write-data length must be 1..256 bytes")
            frame = build_frame(KD_CMD_WRITE_DATA, chunk)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "write-commit" and len(parts) == 1:
            frame = build_frame(KD_CMD_WRITE_COMMIT)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "write-abort" and len(parts) == 1:
            frame = build_frame(KD_CMD_WRITE_ABORT)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "reboot" and len(parts) == 1:
            frame = build_frame(KD_CMD_REBOOT)
            display.line("TX " + spaced_hex(frame))
            uart.send(frame)
        elif cmd == "raw":
            if len(parts) < 2:
                raise ValueError("raw requires hexadecimal bytes")
            payload = normalize_hex(line.strip()[3:].lstrip())
            display.line("TX " + spaced_hex(payload))
            uart.send(payload)
        elif cmd == "quit" and len(parts) == 1:
            return True
        else:
            display.line("error: invalid command or arguments; use help")
    except (RuntimeError, ValueError, TimeoutError) as err:
        display.line("error: " + str(err))
    return False


def console(host: str, port: int) -> int:
    display = Display()
    uart = Uart(display, host, port)
    try:
        uart.connect()
    except RuntimeError as err:
        display.line("error: " + str(err))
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Kestrel Recovery remote diagnostic console"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    console_parser = sub.add_parser(
        "console",
        help="attach to the remote UART endpoint",
    )
    console_parser.add_argument(
        "--host",
        required=True,
        help="host or IP address of the remote UART endpoint",
    )
    console_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="TCP port of the remote UART endpoint (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    if args.command == "console":
        return console(args.host, args.port)
    return 2


if __name__ == "__main__":
    sys.exit(main())

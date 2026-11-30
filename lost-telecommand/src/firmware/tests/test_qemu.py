#!/usr/bin/env python3
"""P02B black-box QEMU firmware acceptance tests.

This test deliberately does not import the P02A executable oracle. Literal
golden bytes come from the neutral JSON fixture; dynamically constructed test
frames use the small, test-only checksum implementation below.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
VECTORS = Path(__file__).resolve().parent / "vectors" / "ltcp1_golden_vectors.json"
UART_PORT = 43210
BOOT_LINES = [
    "KESTREL-3 BACKUP OBC FSW=3.7 MODE=SAFE SEED=C0DEC0DE",
    "LTCP/1 READY",
]


def fixture_crc16(data: bytes) -> int:
    remainder = 0xFFFF
    for octet in data:
        remainder ^= octet << 8
        for _ in range(8):
            remainder <<= 1
            if remainder & 0x10000:
                remainder ^= 0x1021
        remainder &= 0xFFFF
    return remainder


def frame(
    command: int,
    payload: bytes = b"",
    sequence: int = 0,
    control: int = 0x10,
    apid: int = 0x0357,
) -> bytes:
    body = bytes((command,)) + payload
    coverage = bytes(
        (
            control,
            apid >> 8,
            apid & 0xFF,
            sequence & 0xFF,
            sequence >> 8,
            len(body),
        )
    ) + body
    checksum = fixture_crc16(coverage)
    return b"\xD3\x91" + coverage + checksum.to_bytes(2, "big")


class Firmware:
    def __init__(self, image: Path):
        self.image = image
        self.process: subprocess.Popen[bytes] | None = None
        self.sock: socket.socket | None = None
        self.buffer = bytearray()

    def __enter__(self) -> "Firmware":
        command = [
            "qemu-system-arm",
            "-M", "mps2-an385",
            "-cpu", "cortex-m3",
            "-accel", "tcg",
            "-display", "none",
            "-monitor", "none",
            "-serial", f"tcp:127.0.0.1:{UART_PORT},server=on,wait=on,nodelay=on",
            "-kernel", str(self.image),
        ]
        self.process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                _, stderr = self.process.communicate()
                raise AssertionError(
                    f"QEMU exited before UART connection for {self.image}: "
                    f"{stderr.decode(errors='replace')}"
                )
            try:
                self.sock = socket.create_connection(
                    ("127.0.0.1", UART_PORT), timeout=0.2
                )
                self.sock.settimeout(2.0)
                break
            except OSError:
                time.sleep(0.02)
        if self.sock is None:
            self._stop()
            raise AssertionError(f"UART port {UART_PORT} did not open")
        self.expect(BOOT_LINES)
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self._stop()

    def _stop(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2.0)
            self.process = None

    def send(self, payload: bytes, fragments: list[int] | None = None) -> None:
        assert self.sock is not None
        if fragments is None:
            self.sock.sendall(payload)
            return
        offset = 0
        for size in fragments:
            self.sock.sendall(payload[offset : offset + size])
            offset += size
        self.sock.sendall(payload[offset:])

    def _line(self) -> str:
        assert self.sock is not None
        deadline = time.monotonic() + 2.0
        while b"\n" not in self.buffer:
            if time.monotonic() >= deadline:
                raise AssertionError(
                    f"timeout reading UART line from {self.image}; partial={self.buffer!r}"
                )
            chunk = self.sock.recv(4096)
            if not chunk:
                raise AssertionError("UART disconnected before complete line")
            self.buffer.extend(chunk)
        raw, _, remainder = self.buffer.partition(b"\n")
        self.buffer[:] = remainder
        if b"\r" in raw:
            raise AssertionError(f"firmware emitted CR byte: {raw!r}")
        return raw.decode("ascii")

    def expect(self, expected: list[str]) -> None:
        actual = [self._line() for _ in expected]
        if actual != expected:
            raise AssertionError(
                f"UART mismatch for {self.image}\nexpected={expected!r}\nactual={actual!r}"
            )

    def transact(
        self,
        payload: bytes,
        expected: list[str],
        fragments: list[int] | None = None,
    ) -> None:
        self.send(payload, fragments)
        self.expect(expected)

    def silent(self, duration: float = 0.08) -> None:
        assert self.sock is not None
        if self.buffer:
            raise AssertionError(f"unexpected buffered UART bytes: {self.buffer!r}")
        old_timeout = self.sock.gettimeout()
        self.sock.settimeout(duration)
        try:
            unexpected = self.sock.recv(4096)
        except socket.timeout:
            unexpected = b""
        finally:
            self.sock.settimeout(old_timeout)
        if unexpected:
            raise AssertionError(f"expected UART silence, received {unexpected!r}")


def parse_hex(text: str) -> bytes:
    return bytes.fromhex(text)


def firmware_outcome(vector: dict[str, object], context: str) -> list[str]:
    expected = vector["expected_outcomes"]
    assert isinstance(expected, dict)
    outcomes = expected["firmware"]
    assert isinstance(outcomes, list)
    for outcome in outcomes:
        assert isinstance(outcome, dict)
        if outcome["context"] == context:
            lines = outcome["uart_lines"]
            assert isinstance(lines, list)
            return [str(line) for line in lines]
    raise AssertionError(f"missing fixture context {context} for {vector['id']}")


def test_literal_vectors(image: Path, vectors: list[dict[str, object]]) -> int:
    by_id = {str(vector["id"]): vector for vector in vectors}
    normal_ids = [
        "GV-P01", "GV-P02", "GV-P03", "GV-P04",
        "GV-D02", "GV-D03", "GV-D04",
        "GV-N01", "GV-N02", "GV-N03", "GV-N04", "GV-N05", "GV-N06",
        "GV-N07", "P02A-SYNC-01", "P02A-SESSION-01", "GV-D01",
    ]
    checks = 0
    with Firmware(image) as firmware:
        for vector_id in normal_ids:
            vector = by_id[vector_id]
            wire = parse_hex(str(vector["serialized_hex"]))
            context = (
                "clean_local_reset_stream_input"
                if vector_id == "P02A-SYNC-01"
                else "clean_local_reset"
            )
            expected = firmware_outcome(vector, context)
            firmware.send(wire)
            if expected:
                firmware.expect(expected)
            else:
                firmware.silent()
            checks += 1

    with Firmware(image) as firmware:
        firmware.transact(
            frame(0x20, b"\x01", sequence=0x0102),
            ["LTCP/1 OK SEQ=0102 CMD=20 DATA=MODE=STANDBY"],
        )
        vector = by_id["GV-N08"]
        firmware.transact(
            parse_hex(str(vector["serialized_hex"])),
            firmware_outcome(vector, "after_successful_set_mode_standby"),
        )
        checks += 1
    return checks


def test_stream_matrix(image: Path) -> int:
    ping = frame(0x01, sequence=0x1234)
    ping_line = ["LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG"]
    checks = 0

    with Firmware(image) as firmware:
        firmware.transact(ping, ping_line)
        checks += 1
        for boundary in range(1, len(ping)):
            firmware.transact(ping, ping_line, [boundary])
            checks += 1
        firmware.transact(ping, ping_line, [1] * len(ping))
        checks += 1
        firmware.transact(ping + ping, ping_line + ping_line)
        checks += 1
        firmware.transact(b"\x00\x7F\x91\xD2" + ping, ping_line)
        checks += 1
        firmware.transact(b"\xD3" + ping, ping_line)
        checks += 1
        firmware.transact(b"\xD3\x00\x91" + ping, ping_line)
        checks += 1

        firmware.send(ping[:-1])
        firmware.silent()
        checks += 1

    with Firmware(image) as firmware:
        firmware.transact(ping, ping_line)
        checks += 1

        invalid_lengths = [0] + list(range(18, 256))
        payload = bytearray()
        expected: list[str] = []
        for body_length in invalid_lengths:
            payload.extend(b"\xD3\x91\x10\x03\x57\x00\x00" + bytes((body_length,)))
            payload.extend(ping)
            expected.extend(["LTCP/1 REJECT CODE=LENGTH", ping_line[0]])
        firmware.transact(bytes(payload), expected)
        checks += len(invalid_lengths)

        consumed_length = b"\xD3\x91\x10\x03\x57\x00\x00\xD3\x91" + ping
        firmware.transact(
            consumed_length,
            ["LTCP/1 REJECT CODE=LENGTH", ping_line[0]],
        )
        checks += 1

        bad_final_d3 = bytearray(ping)
        bad_final_d3[-1] = 0xD3
        firmware.transact(
            bytes(bad_final_d3) + b"\x91" + ping,
            ["LTCP/1 REJECT CODE=CRC", ping_line[0]],
        )
        checks += 1

        maximum = frame(0x99, bytes(range(16)), sequence=0x2222)
        if len(maximum) != 27:
            raise AssertionError("maximum test frame is not 27 bytes")
        firmware.transact(maximum, ["LTCP/1 REJECT CODE=COMMAND"])
        checks += 1

        firmware.transact(
            b"garbage" + frame(0x42) + b"noise" + frame(0x01),
            ["LTCP/1 REJECT CODE=COMMAND", "LTCP/1 OK SEQ=0000 CMD=01 DATA=PONG"],
        )
        checks += 1

        telemetry_rejected = frame(0x12, b"\x02", sequence=0x7777)
        firmware.transact(
            telemetry_rejected,
            [f"LTCP/1 OK SEQ=7777 CMD=12 DATA=REJECTED={len(invalid_lengths) + 4:08X}"],
        )
        checks += 1
    return checks


def test_precedence_and_diagnostic(image: Path) -> int:
    checks = 0
    local_payload = b"\x07\xE7\x57\xCE\x86"

    with Firmware(image) as firmware:
        wrong_version_bad_crc = bytearray(frame(0x01, control=0x20))
        wrong_version_bad_crc[-1] ^= 1
        firmware.transact(bytes(wrong_version_bad_crc), ["LTCP/1 REJECT CODE=VERSION"])
        checks += 1

        bad_crc_apid = bytearray(frame(0x42, apid=0x0356))
        bad_crc_apid[-1] ^= 1
        firmware.transact(bytes(bad_crc_apid), ["LTCP/1 REJECT CODE=CRC"])
        checks += 1
        firmware.transact(frame(0x42, apid=0x0356), ["LTCP/1 REJECT CODE=APID"])
        checks += 1

        diagnostic_failures = [
            (frame(0xD7, b"\x08\xE7\x57\xCE\x86", sequence=0x4A90), "PAYLOAD"),
            (frame(0xD7, b"", sequence=0x4A90), "PAYLOAD"),
            (frame(0xD7, local_payload + b"\x00", sequence=0x4A90), "PAYLOAD"),
            (frame(0xD7, local_payload, sequence=0x4A91), "SESSION"),
            (frame(0xD7, b"\x07\xE6\x57\xCE\x86", sequence=0x4A90), "SESSION"),
            (frame(0xD7, local_payload, sequence=0x4A90, apid=0x0356), "APID"),
            (frame(0xD7, local_payload, sequence=0x4A90, control=0x20), "VERSION"),
        ]
        for wire, code in diagnostic_failures:
            firmware.transact(wire, [f"LTCP/1 REJECT CODE={code}"])
            checks += 1

        firmware.transact(
            frame(0xD7, local_payload, sequence=0x4A90),
            ["LTCP/1 OK SEQ=4A90 CMD=D7 DATA=DIAGNOSTIC", "LOCAL_PROOF_OK"],
        )
        checks += 1
        firmware.transact(
            frame(0xD7, local_payload, sequence=0x4A90),
            ["LTCP/1 REJECT CODE=STATE"],
        )
        checks += 1
        firmware.transact(frame(0x20, b"\x00"), ["LTCP/1 REJECT CODE=STATE"])
        checks += 1

    with Firmware(image) as firmware:
        firmware.transact(
            frame(0x20, b"\x01"),
            ["LTCP/1 OK SEQ=0000 CMD=20 DATA=MODE=STANDBY"],
        )
        bad_session_but_state_first = frame(
            0xD7, b"\x07\x00\x00\x00\x00", sequence=0
        )
        firmware.transact(bad_session_but_state_first, ["LTCP/1 REJECT CODE=STATE"])
        checks += 1
    return checks


def test_command_matrix(image: Path) -> int:
    sequences = (0x0000, 0x0001, 0x7FFF, 0x8000, 0xFFFF)
    accepted = 0
    rejected = 0
    mode = "SAFE"
    checks = 0

    with Firmware(image) as firmware:
        for command, static_data in ((0x01, "PONG"), (0x11, "FSW=3.7")):
            for sequence in sequences:
                accepted = (accepted + 1) & 0xFFFFFFFF
                firmware.transact(
                    frame(command, sequence=sequence),
                    [f"LTCP/1 OK SEQ={sequence:04X} CMD={command:02X} DATA={static_data}"],
                )
                checks += 1

        for sequence in sequences:
            accepted = (accepted + 1) & 0xFFFFFFFF
            firmware.transact(
                frame(0x10, sequence=sequence),
                [f"LTCP/1 OK SEQ={sequence:04X} CMD=10 MODE={mode}"],
            )
            checks += 1

        for channel in (0, 1, 2):
            for sequence in sequences:
                accepted = (accepted + 1) & 0xFFFFFFFF
                if channel == 0:
                    data = "SEED=C0DEC0DE"
                elif channel == 1:
                    data = f"ACCEPTED={accepted:08X}"
                else:
                    data = f"REJECTED={rejected:08X}"
                firmware.transact(
                    frame(0x12, bytes((channel,)), sequence=sequence),
                    [f"LTCP/1 OK SEQ={sequence:04X} CMD=12 DATA={data}"],
                )
                checks += 1

        for value, new_mode in ((0, "SAFE"), (1, "STANDBY"), (2, "RUNNING")):
            for sequence in sequences:
                accepted = (accepted + 1) & 0xFFFFFFFF
                mode = new_mode
                firmware.transact(
                    frame(0x20, bytes((value,)), sequence=sequence),
                    [f"LTCP/1 OK SEQ={sequence:04X} CMD=20 DATA=MODE={mode}"],
                )
                checks += 1

        invalids = [
            frame(0x01, b"\x00"), frame(0x10, b"\x00"), frame(0x11, b"\x00"),
            frame(0x12), frame(0x12, b"\x03"), frame(0x12, b"\x00\x00"),
            frame(0x20), frame(0x20, b"\x03"), frame(0x20, b"\x00\x00"),
        ]
        for wire in invalids:
            firmware.transact(wire, ["LTCP/1 REJECT CODE=PAYLOAD"])
            rejected = (rejected + 1) & 0xFFFFFFFF
            checks += 1

        firmware.transact(frame(0x42), ["LTCP/1 REJECT CODE=COMMAND"])
        rejected += 1
        checks += 1
        firmware.transact(
            frame(0x12, b"\x02", sequence=0x2222),
            [f"LTCP/1 OK SEQ=2222 CMD=12 DATA=REJECTED={rejected:08X}"],
        )
        checks += 1

    return checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--organizer", type=Path, required=True)
    parser.add_argument("--participant", type=Path, required=True)
    parser.add_argument("--comparison", type=Path, required=True)
    args = parser.parse_args()

    document = json.loads(VECTORS.read_text(encoding="utf-8"))
    vectors = document["frame_vectors"]
    if not isinstance(vectors, list):
        raise AssertionError("frame_vectors fixture is not a list")

    total = 0
    for image in (args.organizer, args.participant, args.comparison):
        if not image.is_file():
            raise AssertionError(f"missing firmware image: {image}")
        total += test_literal_vectors(image, vectors)
        total += test_stream_matrix(image)
        total += test_precedence_and_diagnostic(image)
        total += test_command_matrix(image)
    print(f"QEMU firmware contract: PASS ({total} cases)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as error:
        print(f"QEMU firmware contract: FAIL: {error}", file=sys.stderr)
        raise SystemExit(1)

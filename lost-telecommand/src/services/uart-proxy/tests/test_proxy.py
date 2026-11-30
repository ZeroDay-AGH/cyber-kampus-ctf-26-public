#!/usr/bin/env python3
"""Unit tests for the UART proxy verifier (no QEMU required)."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from config import ConfigurationError, Settings
from diag import is_diagnostic_mode_status
from ltcp import (
    UplinkProof,
    crc16_ccitt_false,
    derive_session_response,
    is_valid_diagnostic_frame,
    try_parse_complete_frame,
)
from proxy import SessionGate, handle_client
from qemu import QemuSession
from qemu_uart import QemuUartSession


def build_frame(
    command: int,
    payload: bytes = b"",
    *,
    sequence: int = 0,
    control: int = 0x10,
    apid: int = 0x0357,
) -> bytes:
    body = bytes([command]) + payload
    head = (
        bytes([0xD3, 0x91, control, (apid >> 8) & 0xFF, apid & 0xFF])
        + sequence.to_bytes(2, "little")
        + bytes([len(body)])
        + body
    )
    return head + crc16_ccitt_false(head[2:]).to_bytes(2, "big")


def build_diagnostic(seed: int, sequence: int = 0) -> bytes:
    response = derive_session_response(seed, sequence)
    return build_frame(0xD7, bytes([0x07]) + response.to_bytes(4, "little"), sequence=sequence)


STATUS_FRAME = build_frame(0x10)


class InspectTests(unittest.TestCase):
    def test_diagnostic_mode_status(self) -> None:
        self.assertTrue(
            is_diagnostic_mode_status(
                b"LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n"
            )
        )
        self.assertFalse(
            is_diagnostic_mode_status(
                b"LTCP/1 OK SEQ=0000 CMD=10 MODE=SAFE\n"
            )
        )
        self.assertFalse(
            is_diagnostic_mode_status(
                b"LTCP/1 OK SEQ=0000 CMD=10 DATA=MODE=DIAGNOSTIC\n"
            )
        )
        self.assertFalse(
            is_diagnostic_mode_status(
                b"LTCP/1 OK SEQ=4A90 CMD=D7 DATA=DIAGNOSTIC\n"
            )
        )
        self.assertFalse(
            is_diagnostic_mode_status(
                b"LTCP/1 OK SEQ=0000 CMD=10 XMODE=DIAGNOSTIC\n"
            )
        )


class LtcpTests(unittest.TestCase):
    def test_crc_check_vector(self) -> None:
        self.assertEqual(crc16_ccitt_false(b"123456789"), 0x29B1)

    def test_local_diagnostic_response(self) -> None:
        self.assertEqual(derive_session_response(0xC0DEC0DE, 0), 0x86CE57E7)

    def test_parse_and_validate_diagnostic(self) -> None:
        seed = 0xC0DEC0DE
        wire = build_diagnostic(seed, sequence=0)
        parsed, consumed = try_parse_complete_frame(wire)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(consumed, len(wire))
        self.assertTrue(is_valid_diagnostic_frame(parsed, seed))
        self.assertFalse(is_valid_diagnostic_frame(parsed, seed ^ 1))

    def test_uplink_proof_requires_both_frames(self) -> None:
        seed = 0xA11CEDED
        proof = UplinkProof(seed=seed)
        forward, injections = proof.feed(build_diagnostic(seed, sequence=0x1234))
        self.assertTrue(forward)
        self.assertEqual(injections, [])
        self.assertTrue(proof.saw_valid_diagnostic)
        self.assertFalse(proof.ready_for_award)
        forward, injections = proof.feed(STATUS_FRAME)
        self.assertTrue(forward)
        self.assertEqual(injections, [])
        self.assertTrue(proof.saw_valid_status)
        self.assertTrue(proof.ready_for_award)

    def test_uplink_proof_rejects_wrong_response(self) -> None:
        seed = 0xC0DEC0DE
        proof = UplinkProof(seed=seed)
        bad = build_frame(0xD7, bytes([0x07, 0, 0, 0, 0]), sequence=0)
        forward, _ = proof.feed(bad + STATUS_FRAME)
        self.assertTrue(forward)
        self.assertFalse(proof.saw_valid_diagnostic)
        self.assertTrue(proof.saw_valid_status)
        self.assertFalse(proof.ready_for_award)

    def test_uplink_proof_handles_noise_and_chunks(self) -> None:
        seed = 0xC0DEC0DE
        proof = UplinkProof(seed=seed)
        frame = build_diagnostic(seed) + STATUS_FRAME
        proof.feed(b"\xff\x00" + frame[:5])
        proof.feed(frame[5:])
        self.assertTrue(proof.ready_for_award)

    def test_set_mode_running_is_intercepted(self) -> None:
        proof = UplinkProof(seed=0xC0DEC0DE)
        running = build_frame(0x20, b"\x02", sequence=0x00AA)
        forward, injections = proof.feed(running + STATUS_FRAME)
        self.assertEqual(forward, STATUS_FRAME)
        self.assertEqual(len(injections), 1)
        self.assertIn(b"DATA=MODE=RUNNING\n", injections[0])
        self.assertIn(b"*** RST -> SAFE\n", injections[0])
        self.assertTrue(proof.saw_valid_status)


class SettingsTests(unittest.TestCase):
    def test_requires_flag_and_elf(self) -> None:
        with tempfile.NamedTemporaryFile() as handle:
            settings = Settings(ctf_flag="flag{x}", firmware_elf=Path(handle.name))
            self.assertEqual(settings.listen_port, 43210)
        with self.assertRaises(ConfigurationError):
            Settings(ctf_flag="", firmware_elf=Path("/tmp/nope"))
        with self.assertRaises(ConfigurationError):
            Settings(ctf_flag="flag{x}", firmware_elf=Path("/tmp/nope-missing-elf"))


class SessionGateTests(unittest.TestCase):
    def test_capacity(self) -> None:
        async def run() -> None:
            gate = SessionGate(1)
            self.assertTrue(await gate.acquire())
            self.assertFalse(await gate.acquire())
            await gate.release()
            self.assertTrue(await gate.acquire())
            await gate.release()

        asyncio.run(run())


class FakeFirmware:
    def __init__(
        self,
        lines: list[bytes],
        seed: int = 0xC0DEC0DE,
        *,
        wait_for_uplink: bool = False,
    ) -> None:
        self.seed = seed
        self.boot_banner = (
            f"KESTREL-3 BACKUP OBC FSW=3.7 MODE=SAFE SEED={seed:08X}\n"
            "LTCP/1 READY\n"
        ).encode("ascii")
        self._lines = list(lines)
        self._wait_for_uplink = wait_for_uplink
        self._server: asyncio.AbstractServer | None = None

    async def start(self, **_kwargs) -> QemuSession:
        async def serve(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            try:
                if self._wait_for_uplink:
                    await asyncio.wait_for(reader.readexactly(1), timeout=2.0)
                    # Drain whatever else arrived with the first byte.
                    await asyncio.sleep(0.05)
                    while True:
                        try:
                            more = await asyncio.wait_for(reader.read(4096), timeout=0.05)
                        except asyncio.TimeoutError:
                            break
                        if not more:
                            break
                else:
                    await asyncio.sleep(0.02)
                for line in self._lines:
                    writer.write(line)
                    await writer.drain()
                    await asyncio.sleep(0.01)
                while await reader.read(256):
                    pass
            except Exception:
                pass
            finally:
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass

        self._server = await asyncio.start_server(serve, "127.0.0.1", 0)
        port = self._server.sockets[0].getsockname()[1]
        client_reader, client_writer = await asyncio.open_connection(
            "127.0.0.1", port
        )

        async def wait() -> int:
            return 0

        process = SimpleNamespace(
            returncode=0,
            terminate=lambda: None,
            kill=lambda: None,
            wait=wait,
        )
        work = Path(tempfile.mkdtemp(prefix="fake-qemu-"))
        inner = QemuUartSession(
            process=process,  # type: ignore[arg-type]
            uart_reader=client_reader,
            uart_writer=client_writer,
            boot_capture=self.boot_banner,
            work_dir=work,
            uart_port=port,
            metadata={"seed": self.seed},
            _scratch_files=[],
        )
        return QemuSession(seed=self.seed, inner=inner)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None


class ProxyIntegrationTests(unittest.TestCase):
    def _run_session(
        self,
        *,
        seed: int,
        uplink: bytes,
        lines: list[bytes],
        wait_until: bytes,
        wait_for_uplink: bool = True,
    ) -> bytes:
        async def run() -> bytes:
            with tempfile.NamedTemporaryFile() as handle:
                settings = Settings(
                    ctf_flag="flag{proxy}",
                    firmware_elf=Path(handle.name),
                    max_sessions=2,
                )
            fake = FakeFirmware(
                lines, seed=seed, wait_for_uplink=wait_for_uplink
            )
            gate = SessionGate(2)
            try:
                server = await asyncio.start_server(
                    lambda r, w: handle_client(
                        r,
                        w,
                        settings=settings,
                        gate=gate,
                        session_factory=fake.start,
                    ),
                    "127.0.0.1",
                    0,
                )
                port = server.sockets[0].getsockname()[1]
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                # Consume boot banner first so uplink inspection is concurrent.
                boot = b""
                while b"READY\n" not in boot:
                    boot += await asyncio.wait_for(reader.read(256), timeout=1.0)
                writer.write(uplink)
                await writer.drain()
                data = boot
                deadline = asyncio.get_running_loop().time() + 3.0
                while wait_until not in data:
                    if asyncio.get_running_loop().time() > deadline:
                        break
                    chunk = await asyncio.wait_for(reader.read(256), timeout=1.0)
                    if not chunk:
                        break
                    data += chunk
                # Extra drain in case FLAG follows the waited line.
                try:
                    data += await asyncio.wait_for(reader.read(256), timeout=0.2)
                except asyncio.TimeoutError:
                    pass
                writer.close()
                await writer.wait_closed()
                server.close()
                await server.wait_closed()
                return data
            finally:
                await fake.stop()

        return asyncio.run(run())

    def test_flag_requires_valid_uplink_and_diagnostic_status(self) -> None:
        seed = 0xC0DEC0DE
        data = self._run_session(
            seed=seed,
            uplink=build_diagnostic(seed) + STATUS_FRAME,
            lines=[
                b"LTCP/1 OK SEQ=0000 CMD=D7 DATA=DIAGNOSTIC\n",
                b"LOCAL_PROOF_OK\n",
                b"LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n",
            ],
            wait_until=b"FLAG flag{proxy}",
        )
        self.assertIn(b"FLAG flag{proxy}", data)

    def test_no_flag_when_status_line_faked_without_valid_frames(self) -> None:
        data = self._run_session(
            seed=0xC0DEC0DE,
            uplink=b"\x00",
            lines=[b"LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n"],
            wait_until=b"CMD=10 MODE=DIAGNOSTIC",
        )
        self.assertIn(b"MODE=DIAGNOSTIC", data)
        self.assertNotIn(b"FLAG ", data)

    def test_no_flag_with_wrong_session_response(self) -> None:
        seed = 0xC0DEC0DE
        bad = build_frame(0xD7, bytes([0x07, 1, 2, 3, 4]), sequence=0)
        data = self._run_session(
            seed=seed,
            uplink=bad + STATUS_FRAME,
            lines=[b"LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n"],
            wait_until=b"CMD=10 MODE=DIAGNOSTIC",
        )
        self.assertIn(b"MODE=DIAGNOSTIC", data)
        self.assertNotIn(b"FLAG ", data)

    def test_no_flag_without_status_request_on_uplink(self) -> None:
        seed = 0xC0DEC0DE
        data = self._run_session(
            seed=seed,
            uplink=build_diagnostic(seed),
            lines=[b"LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n"],
            wait_until=b"CMD=10 MODE=DIAGNOSTIC",
        )
        self.assertIn(b"MODE=DIAGNOSTIC", data)
        self.assertNotIn(b"FLAG ", data)

    def test_no_flag_on_safe_mode(self) -> None:
        seed = 0xC0DEC0DE
        data = self._run_session(
            seed=seed,
            uplink=build_diagnostic(seed) + STATUS_FRAME,
            lines=[b"LTCP/1 OK SEQ=0000 CMD=10 MODE=SAFE\n"],
            wait_until=b"CMD=10 MODE=SAFE",
        )
        self.assertIn(b"CMD=10 MODE=SAFE", data)
        self.assertNotIn(b"FLAG ", data)

    def test_set_mode_running_synthetic_fault(self) -> None:
        data = self._run_session(
            seed=0xC0DEC0DE,
            uplink=build_frame(0x20, b"\x02", sequence=0x00AA),
            lines=[],
            wait_until=b"*** RST -> SAFE",
            wait_for_uplink=False,
        )
        self.assertIn(b"CMD=20 DATA=MODE=RUNNING", data)
        self.assertIn(b"*** IBUSERR ECC=UE SEC=3", data)
        self.assertIn(b"*** RST -> SAFE", data)
        self.assertNotIn(b"FLAG ", data)


if __name__ == "__main__":
    unittest.main()

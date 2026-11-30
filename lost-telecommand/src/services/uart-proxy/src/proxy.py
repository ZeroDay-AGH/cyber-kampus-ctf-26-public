"""Public TCP UART proxy in front of per-connection QEMU firmware."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from config import Settings
from diag import is_diagnostic_mode_status
from ltcp import UplinkProof
from qemu import QemuSession, start_qemu_session


logger = logging.getLogger(__name__)

SessionFactory = Callable[..., Awaitable[QemuSession]]


class SessionGate:
    def __init__(self, maximum: int) -> None:
        self._maximum = maximum
        self._active = 0
        self._lock = asyncio.Lock()

    @property
    def active(self) -> int:
        return self._active

    async def acquire(self) -> bool:
        async with self._lock:
            if self._active >= self._maximum:
                return False
            self._active += 1
            return True

    async def release(self) -> None:
        async with self._lock:
            if self._active > 0:
                self._active -= 1


async def _pipe_client_to_firmware(
    client_reader: asyncio.StreamReader,
    firmware_writer: asyncio.StreamWriter,
    client_writer: asyncio.StreamWriter,
    proof: UplinkProof,
    write_lock: asyncio.Lock,
) -> None:
    while True:
        chunk = await client_reader.read(4096)
        if not chunk:
            return
        forward, injections = proof.feed(chunk)
        if forward:
            firmware_writer.write(forward)
            await firmware_writer.drain()
        for blob in injections:
            async with write_lock:
                client_writer.write(blob)
                await client_writer.drain()
            logger.info("intercepted SET_MODE RUNNING (synthetic fault dump)")


async def _pipe_firmware_to_client(
    firmware_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    *,
    flag_line: bytes,
    boot_bytes: bytes,
    proof: UplinkProof,
    write_lock: asyncio.Lock,
) -> None:
    async with write_lock:
        client_writer.write(boot_bytes)
        await client_writer.drain()

    pending = bytearray()
    awarded = False
    while True:
        chunk = await firmware_reader.read(4096)
        if not chunk:
            if pending:
                async with write_lock:
                    client_writer.write(bytes(pending))
                    await client_writer.drain()
            return
        pending.extend(chunk)
        while True:
            newline = pending.find(b"\n")
            if newline < 0:
                break
            line = bytes(pending[: newline + 1])
            del pending[: newline + 1]
            async with write_lock:
                client_writer.write(line)
                await client_writer.drain()
                if (
                    not awarded
                    and proof.ready_for_award
                    and is_diagnostic_mode_status(line)
                ):
                    client_writer.write(flag_line)
                    await client_writer.drain()
                    awarded = True
                    logger.info(
                        "flag awarded seed=%08X diagnostic=%s status=%s",
                        proof.seed,
                        proof.saw_valid_diagnostic,
                        proof.saw_valid_status,
                    )


async def handle_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    *,
    settings: Settings,
    gate: SessionGate,
    session_factory: SessionFactory | None = None,
) -> None:
    peer = client_writer.get_extra_info("peername")
    if not await gate.acquire():
        client_writer.write(b"LTCP/1 BUSY\n")
        await client_writer.drain()
        client_writer.close()
        await client_writer.wait_closed()
        return

    session: QemuSession | None = None
    try:
        factory: SessionFactory = session_factory or start_qemu_session
        session = await factory(
            firmware_elf=settings.firmware_elf,
            qemu_binary=settings.qemu_binary,
            mission_seed_address=settings.mission_seed_address,
        )
        flag_line = f"FLAG {settings.ctf_flag}\n".encode("utf-8")
        proof = UplinkProof(seed=session.seed)
        write_lock = asyncio.Lock()
        logger.info("session start peer=%s seed=%08X", peer, session.seed)

        client_to_fw = asyncio.create_task(
            _pipe_client_to_firmware(
                client_reader,
                session.uart_writer,
                client_writer,
                proof,
                write_lock,
            )
        )
        fw_to_client = asyncio.create_task(
            _pipe_firmware_to_client(
                session.uart,
                client_writer,
                flag_line=flag_line,
                boot_bytes=session.boot_banner,
                proof=proof,
                write_lock=write_lock,
            )
        )
        done, pending = await asyncio.wait(
            {client_to_fw, fw_to_client},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        for task in done:
            if task.cancelled():
                continue
            exc = task.exception()
            if exc is not None:
                logger.debug("session pipe error peer=%s: %s", peer, exc)
    except Exception:
        logger.exception("session failed peer=%s", peer)
        try:
            client_writer.write(b"LTCP/1 UNAVAILABLE\n")
            await client_writer.drain()
        except Exception:
            pass
    finally:
        if session is not None:
            await session.close()
        try:
            client_writer.close()
            await client_writer.wait_closed()
        except Exception:
            pass
        await gate.release()
        logger.info("session end peer=%s", peer)


async def _health_handler(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2.0)
    except Exception:
        writer.close()
        await writer.wait_closed()
        return

    path = b"/"
    try:
        first = request.split(b"\r\n", 1)[0]
        parts = first.split()
        if len(parts) >= 2:
            path = parts[1].split(b"?", 1)[0]
    except Exception:
        path = b"/"

    if path == b"/health":
        body = b'{"status":"ok","message":"Healthy"}'
        status = b"200 OK"
    else:
        body = b'{"status":"error","message":"Not Found"}'
        status = b"404 Not Found"

    writer.write(
        b"HTTP/1.1 "
        + status
        + b"\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n"
        + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
        + body
    )
    await writer.drain()
    writer.close()
    await writer.wait_closed()


async def run_proxy(settings: Settings) -> None:
    gate = SessionGate(settings.max_sessions)

    async def on_client(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        await handle_client(reader, writer, settings=settings, gate=gate)

    uart_server = await asyncio.start_server(
        on_client, settings.listen_host, settings.listen_port
    )
    health_server = await asyncio.start_server(
        _health_handler, settings.health_host, settings.health_port
    )
    logger.info(
        "UART proxy on %s:%s (max_sessions=%s) elf=%s",
        settings.listen_host,
        settings.listen_port,
        settings.max_sessions,
        settings.firmware_elf,
    )
    logger.info("health on %s:%s", settings.health_host, settings.health_port)
    async with uart_server, health_server:
        await asyncio.gather(
            uart_server.serve_forever(),
            health_server.serve_forever(),
        )

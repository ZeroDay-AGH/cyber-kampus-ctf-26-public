"""Launch and tear down QEMU sessions with a TCP UART endpoint."""

from __future__ import annotations

import asyncio
import shutil
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import LaunchConfig, MemoryPatch
from .ports import free_tcp_port


@dataclass(slots=True)
class QemuUartSession:
    """Live QEMU process plus connected UART streams."""

    process: asyncio.subprocess.Process
    uart_reader: asyncio.StreamReader
    uart_writer: asyncio.StreamWriter
    boot_capture: bytes
    work_dir: Path
    uart_port: int
    metadata: dict[str, Any] = field(default_factory=dict)
    gdb_port: int | None = None
    _scratch_files: list[Path] = field(default_factory=list)

    @property
    def uart(self) -> asyncio.StreamReader:
        return self.uart_reader

    async def close(self) -> None:
        try:
            self.uart_writer.close()
            await self.uart_writer.wait_closed()
        except Exception:
            pass
        if self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), timeout=2.0)
            except (asyncio.TimeoutError, ProcessLookupError):
                self.process.kill()
                try:
                    await asyncio.wait_for(self.process.wait(), timeout=1.0)
                except (asyncio.TimeoutError, ProcessLookupError):
                    pass
        for path in self._scratch_files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            shutil.rmtree(self.work_dir, ignore_errors=True)
        except OSError:
            pass


def _elf32_vaddr_to_offset(elf: bytes, vaddr: int) -> int:
    if len(elf) < 52 or elf[:4] != b"\x7fELF":
        raise ValueError("not an ELF file")
    ei_class = elf[4]
    if ei_class != 1:
        raise ValueError("only ELF32 firmware images are supported")
    e_phoff = struct.unpack_from("<I", elf, 28)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf, 42)
    for index in range(e_phnum):
        off = e_phoff + index * e_phentsize
        (
            p_type,
            p_offset,
            p_vaddr,
            _p_paddr,
            p_filesz,
            _p_memsz,
            _p_flags,
            _p_align,
        ) = struct.unpack_from("<IIIIIIII", elf, off)
        if p_type != 1:  # PT_LOAD
            continue
        if p_filesz == 0:
            continue
        if p_vaddr <= vaddr < p_vaddr + p_filesz:
            return p_offset + (vaddr - p_vaddr)
    raise ValueError(f"guest VMA 0x{vaddr:x} is not inside a PT_LOAD segment")


def _apply_patches_to_elf(
    source: Path, destination: Path, patches: tuple[MemoryPatch, ...]
) -> None:
    image = bytearray(source.read_bytes())
    for patch in patches:
        offset = _elf32_vaddr_to_offset(image, patch.address)
        end = offset + len(patch.data)
        if end > len(image):
            raise ValueError(
                f"patch {patch.label!r} at 0x{patch.address:x} exceeds ELF size"
            )
        image[offset:end] = patch.data
    destination.write_bytes(image)


def _build_argv(
    config: LaunchConfig,
    *,
    kernel: Path,
    serial_chardev: str,
    gdb_port: int | None,
) -> list[str]:
    machine = config.machine
    argv = [
        machine.binary,
        "-M",
        machine.machine,
        "-cpu",
        machine.cpu,
        "-accel",
        machine.accel,
        "-display",
        machine.display,
        "-monitor",
        machine.monitor,
        # mps2-an385 has a LAN9118 that QEMU would otherwise wire to an
        # open user-mode network. Keep the NIC (this firmware stalls when it
        # has no peer) but isolate it: restrict=on lets the guest reach
        # neither the container nor anything outside.
        "-nic",
        "user,restrict=on",
        "-serial",
        serial_chardev,
    ]
    if config.halt_cpu or gdb_port is not None:
        argv.append("-S")
    if gdb_port is not None:
        argv.extend(["-gdb", f"tcp:127.0.0.1:{gdb_port}"])
    argv.extend(list(machine.extra_args))
    argv.extend(["-kernel", str(kernel)])
    return argv


async def _read_stderr(process: asyncio.subprocess.Process) -> str:
    if process.stderr is None:
        return ""
    try:
        err = await asyncio.wait_for(process.stderr.read(), timeout=0.5)
    except asyncio.TimeoutError:
        return ""
    return err.decode("utf-8", errors="replace")


async def _wait_for_marker(
    reader: asyncio.StreamReader,
    marker: bytes,
    *,
    deadline: float,
    include_marker: bool,
    process: asyncio.subprocess.Process,
) -> bytes:
    buffered = bytearray()
    loop = asyncio.get_running_loop()
    while loop.time() < deadline:
        if process.returncode is not None:
            raise RuntimeError(
                "QEMU exited before ready marker: " + await _read_stderr(process)
            )
        try:
            chunk = await asyncio.wait_for(reader.read(256), timeout=0.5)
        except asyncio.TimeoutError:
            continue
        if not chunk:
            raise RuntimeError(
                "QEMU UART closed before ready marker: "
                + await _read_stderr(process)
            )
        buffered.extend(chunk)
        index = buffered.find(marker)
        if index >= 0:
            end = index + len(marker) if include_marker else index
            return bytes(buffered[:end])
    raise RuntimeError(
        "timed out waiting for UART ready marker: "
        + repr(marker)
        + " partial="
        + repr(bytes(buffered))
    )


async def launch_qemu_uart(
    config: LaunchConfig,
    *,
    metadata: dict[str, Any] | None = None,
) -> QemuUartSession:
    """Start QEMU, connect to its UART TCP server, optionally capture boot text."""

    firmware = Path(config.firmware)
    if not firmware.is_file():
        raise FileNotFoundError(f"firmware ELF not found: {firmware}")

    work_dir = Path(tempfile.mkdtemp(prefix=config.work_dir_prefix))
    scratch: list[Path] = []
    kernel = firmware
    if config.patches:
        kernel = work_dir / "firmware.patched.elf"
        _apply_patches_to_elf(firmware, kernel, config.patches)
        scratch.append(kernel)

    uart_port = free_tcp_port(config.serial.host)
    gdb_port = config.gdb_port
    if config.halt_cpu and gdb_port is None:
        gdb_port = free_tcp_port("127.0.0.1")

    serial_chardev = config.serial.qemu_chardev(uart_port)
    argv = _build_argv(
        config,
        kernel=kernel,
        serial_chardev=serial_chardev,
        gdb_port=gdb_port if (config.halt_cpu or config.gdb_port) else None,
    )

    process = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )

    reader: asyncio.StreamReader | None = None
    writer: asyncio.StreamWriter | None = None
    last_error: Exception | None = None
    loop = asyncio.get_running_loop()
    deadline = loop.time() + config.connect_timeout_seconds

    try:
        while loop.time() < deadline:
            if process.returncode is not None:
                raise RuntimeError(
                    "QEMU exited before UART accept: "
                    + await _read_stderr(process)
                )
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(config.serial.host, uart_port),
                    timeout=0.25,
                )
                break
            except (OSError, asyncio.TimeoutError) as err:
                last_error = err
                await asyncio.sleep(0.05)
        else:
            raise RuntimeError(f"could not connect to QEMU UART: {last_error}")

        assert reader is not None and writer is not None
        boot_capture = b""
        if config.ready is not None:
            ready_deadline = loop.time() + config.ready.timeout_seconds
            boot_capture = await _wait_for_marker(
                reader,
                config.ready.marker,
                deadline=ready_deadline,
                include_marker=config.ready.include_marker,
                process=process,
            )
    except Exception:
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
        if process.returncode is None:
            process.kill()
            await process.wait()
        shutil.rmtree(work_dir, ignore_errors=True)
        raise

    return QemuUartSession(
        process=process,
        uart_reader=reader,
        uart_writer=writer,
        boot_capture=boot_capture,
        work_dir=work_dir,
        uart_port=uart_port,
        metadata=dict(metadata or {}),
        gdb_port=gdb_port,
        _scratch_files=scratch,
    )

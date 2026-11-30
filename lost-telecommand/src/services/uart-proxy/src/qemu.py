"""Mission-seeded sessions using the service's internal QEMU launcher."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path

from qemu_uart import (
    LaunchConfig,
    MachineSpec,
    MemoryPatch,
    QemuUartSession,
    ReadyPolicy,
    launch_qemu_uart,
)


DEFAULT_SEED_ADDRESS = 0x400
READY_MARKER = b"LTCP/1 READY\n"
MPS2_MACHINE = MachineSpec(
    binary="qemu-system-arm",
    machine="mps2-an385",
    cpu="cortex-m3",
    accel="tcg",
)


@dataclass(slots=True)
class QemuSession:
    """Challenge-facing session: QEMU handle plus mission seed."""

    seed: int
    inner: QemuUartSession

    @property
    def uart(self):
        return self.inner.uart_reader

    @property
    def uart_writer(self):
        return self.inner.uart_writer

    @property
    def boot_banner(self) -> bytes:
        return self.inner.boot_capture

    async def close(self) -> None:
        await self.inner.close()


async def start_qemu_session(
    *,
    firmware_elf: Path,
    qemu_binary: str = "qemu-system-arm",
    seed: int | None = None,
    mission_seed_address: int = DEFAULT_SEED_ADDRESS,
) -> QemuSession:
    if seed is None:
        seed = secrets.randbits(32)
    seed &= 0xFFFFFFFF

    machine = MachineSpec(
        binary=qemu_binary,
        machine=MPS2_MACHINE.machine,
        cpu=MPS2_MACHINE.cpu,
        accel=MPS2_MACHINE.accel,
    )
    config = LaunchConfig(
        firmware=Path(firmware_elf),
        machine=machine,
        patches=(
            MemoryPatch(
                address=mission_seed_address,
                data=seed.to_bytes(4, "little"),
                label="mission-seed",
            ),
        ),
        ready=ReadyPolicy(marker=READY_MARKER, timeout_seconds=10.0),
        work_dir_prefix="ltcp-qemu-",
    )
    inner = await launch_qemu_uart(config, metadata={"seed": seed})
    return QemuSession(seed=seed, inner=inner)

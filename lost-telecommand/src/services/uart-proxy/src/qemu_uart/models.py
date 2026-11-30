"""Declarative QEMU launch configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class MemoryPatch:
    """Bytes written into a temporary kernel ELF at guest VMA ``address``.

    Applied by rewriting a per-session ELF copy before ``-kernel`` (avoids
    QEMU ``loader`` ROM overlap with the firmware image).
    """

    address: int
    data: bytes
    label: str = "patch"

    def __post_init__(self) -> None:
        if self.address < 0:
            raise ValueError("memory patch address must be non-negative")
        if not self.data:
            raise ValueError("memory patch data must be non-empty")


@dataclass(frozen=True, slots=True)
class MachineSpec:
    """QEMU system emulator identity and base machine flags."""

    binary: str = "qemu-system-arm"
    machine: str = "mps2-an385"
    cpu: str = "cortex-m3"
    accel: str = "tcg"
    display: str = "none"
    monitor: str = "none"
    extra_args: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SerialSpec:
    """Guest UART exposed as a host TCP server."""

    host: str = "127.0.0.1"
    wait_for_client: bool = True
    nodelay: bool = True

    def qemu_chardev(self, port: int) -> str:
        wait = "on" if self.wait_for_client else "off"
        nodelay = "on" if self.nodelay else "off"
        return (
            f"tcp:{self.host}:{port},server=on,wait={wait},nodelay={nodelay}"
        )


@dataclass(frozen=True, slots=True)
class ReadyPolicy:
    """Optional UART boot capture until ``marker`` is observed."""

    marker: bytes
    timeout_seconds: float = 10.0
    include_marker: bool = True

    def __post_init__(self) -> None:
        if not self.marker:
            raise ValueError("ready marker must be non-empty")
        if self.timeout_seconds <= 0:
            raise ValueError("ready timeout must be positive")


@dataclass(frozen=True, slots=True)
class LaunchConfig:
    """Full description of one disposable QEMU UART session."""

    firmware: Path
    machine: MachineSpec = field(default_factory=MachineSpec)
    serial: SerialSpec = field(default_factory=SerialSpec)
    patches: tuple[MemoryPatch, ...] = ()
    ready: ReadyPolicy | None = None
    gdb_port: int | None = None
    halt_cpu: bool = False
    work_dir_prefix: str = "qemu-uart-"
    connect_timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.firmware:
            raise ValueError("firmware path is required")
        if self.connect_timeout_seconds <= 0:
            raise ValueError("connect timeout must be positive")
        if self.gdb_port is not None and self.gdb_port <= 0:
            raise ValueError("gdb_port must be positive when set")

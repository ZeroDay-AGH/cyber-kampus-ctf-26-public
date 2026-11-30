"""Runtime configuration for the UART proxy verifier."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(RuntimeError):
    """Deliberately non-sensitive startup failure."""


@dataclass(frozen=True, slots=True)
class Settings:
    ctf_flag: str
    firmware_elf: Path
    listen_host: str = "0.0.0.0"
    listen_port: int = 43210
    health_host: str = "0.0.0.0"
    health_port: int = 8080
    max_sessions: int = 4
    qemu_binary: str = "qemu-system-arm"
    mission_seed_address: int = 0x400

    def __post_init__(self) -> None:
        if not self.ctf_flag:
            raise ConfigurationError("CTF_FLAG is required")
        if self.listen_port <= 0 or self.health_port <= 0:
            raise ConfigurationError("invalid listen port")
        if self.max_sessions < 1:
            raise ConfigurationError("max_sessions must be >= 1")
        if not self.firmware_elf.is_file():
            raise ConfigurationError("firmware ELF is missing")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if environ is None else environ
        here = Path(__file__).resolve()
        # Docker: /app/firmware/...; dev: Challenge-1/build/firmware/...
        candidates: list[Path] = []
        if "FIRMWARE_ELF" in source and source["FIRMWARE_ELF"]:
            candidates.append(Path(source["FIRMWARE_ELF"]))
        for parent in here.parents:
            candidates.append(parent / "firmware" / "obc.organizer.elf")
            candidates.append(parent / "build" / "firmware" / "obc.organizer.elf")
        candidates.append(Path("build/firmware/obc.organizer.elf").resolve())

        elf = next((path for path in candidates if path.is_file()), None)
        if elf is None:
            elf = Path(source.get("FIRMWARE_ELF", "/app/firmware/obc.organizer.elf"))
        return cls(
            ctf_flag=source.get("CTF_FLAG", ""),
            firmware_elf=elf,
            listen_host=source.get("LISTEN_HOST", "0.0.0.0"),
            listen_port=int(source.get("LISTEN_PORT", "43210")),
            health_host=source.get("HEALTH_HOST", "0.0.0.0"),
            health_port=int(source.get("HEALTH_PORT", "8080")),
            max_sessions=int(source.get("MAX_SESSIONS", "4")),
            qemu_binary=source.get("QEMU_BINARY", "qemu-system-arm"),
            mission_seed_address=int(source.get("MISSION_SEED_ADDRESS", "0x400"), 0),
        )

#!/usr/bin/env python3
"""Unit tests for qemu_uart configuration helpers."""

from __future__ import annotations

import unittest
from pathlib import Path

from qemu_uart import LaunchConfig, MachineSpec, MemoryPatch, ReadyPolicy, SerialSpec
from qemu_uart.session import _apply_patches_to_elf, _elf32_vaddr_to_offset


class ModelTests(unittest.TestCase):
    def test_serial_chardev(self) -> None:
        serial = SerialSpec(wait_for_client=True, nodelay=True)
        self.assertEqual(
            serial.qemu_chardev(43210),
            "tcp:127.0.0.1:43210,server=on,wait=on,nodelay=on",
        )
        serial_off = SerialSpec(wait_for_client=False, nodelay=False)
        self.assertEqual(
            serial_off.qemu_chardev(9),
            "tcp:127.0.0.1:9,server=on,wait=off,nodelay=off",
        )

    def test_patch_validation(self) -> None:
        MemoryPatch(address=0x400, data=b"\x01\x02")
        with self.assertRaises(ValueError):
            MemoryPatch(address=-1, data=b"\x00")
        with self.assertRaises(ValueError):
            MemoryPatch(address=0, data=b"")

    def test_launch_config_defaults(self) -> None:
        config = LaunchConfig(firmware=Path("obc.elf"))
        self.assertEqual(config.machine.machine, "mps2-an385")
        self.assertIsNone(config.ready)
        self.assertEqual(config.patches, ())

    def test_ready_policy(self) -> None:
        ReadyPolicy(marker=b"READY\n")
        with self.assertRaises(ValueError):
            ReadyPolicy(marker=b"")
        with self.assertRaises(ValueError):
            ReadyPolicy(marker=b"x", timeout_seconds=0)


class ExtensibilityTests(unittest.TestCase):
    def test_extra_args_and_multiple_patches(self) -> None:
        config = LaunchConfig(
            firmware=Path("fw.elf"),
            machine=MachineSpec(
                binary="qemu-system-arm",
                extra_args=("-semihosting",),
            ),
            patches=(
                MemoryPatch(0x100, b"\x01", label="a"),
                MemoryPatch(0x200, b"\x02\x03", label="b"),
            ),
            ready=ReadyPolicy(marker=b"OK\n"),
            halt_cpu=True,
            gdb_port=1234,
        )
        self.assertEqual(len(config.patches), 2)
        self.assertEqual(config.machine.extra_args, ("-semihosting",))
        self.assertTrue(config.halt_cpu)


class ElfPatchTests(unittest.TestCase):
    def test_patch_mission_seed_in_organizer_elf(self) -> None:
        root = Path(__file__).resolve().parents[3]
        elf = root / "build" / "firmware" / "obc.organizer.elf"
        if not elf.is_file():
            self.skipTest("organizer ELF not built")
        raw = elf.read_bytes()
        offset = _elf32_vaddr_to_offset(raw, 0x400)
        self.assertEqual(raw[offset : offset + 4], (0xC0DEC0DE).to_bytes(4, "little"))
        out = elf.with_suffix(".patched-test.elf")
        try:
            _apply_patches_to_elf(
                elf,
                out,
                (MemoryPatch(0x400, (0x11223344).to_bytes(4, "little")),),
            )
            patched = out.read_bytes()
            self.assertEqual(
                patched[offset : offset + 4],
                (0x11223344).to_bytes(4, "little"),
            )
        finally:
            out.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

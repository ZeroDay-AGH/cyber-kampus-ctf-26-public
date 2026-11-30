"""Build layout checks that do not compile or download firmware."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class BuildLayoutTests(unittest.TestCase):
    def test_shell_syntax(self):
        for directory in ("firmware", "services", "runtime"):
            for path in (ROOT / directory).rglob("*.sh"):
                with self.subTest(script=path.relative_to(ROOT)):
                    subprocess.run(["bash", "-n", str(path)], check=True)

    def test_build_stages_use_shared_output_paths(self):
        stages = (
            "services/seriald",
            "firmware/rootfs",
            "firmware/kernel",
            "firmware/device",
            "firmware/disk",
        )
        for build_dir in ("build", "custom-build"):
            with self.subTest(build_dir=build_dir):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    firmware = root / "firmware"
                    firmware.mkdir()
                    for name in ("build.sh", "paths.sh"):
                        shutil.copyfile(ROOT / "firmware" / name, firmware / name)
                    for stage in stages:
                        script = root / stage / "build.sh"
                        script.parent.mkdir(parents=True, exist_ok=True)
                        script.write_text(
                            "#!/bin/sh\nset -eu\n"
                            f'printf "%s|%s|%s\\n" "{stage}" "$BUILD_DIR" '
                            '"$FIRMWARE_OUT" >> "$STAGE_TRACE"\n'
                        )
                        script.chmod(0o755)
                    environment = dict(os.environ)
                    environment.pop("FIRMWARE_OUT", None)
                    environment.update(
                        BUILD_DIR=build_dir, STAGE_TRACE=str(root / "trace")
                    )
                    result = subprocess.run(
                        ["bash", str(firmware / "build.sh")],
                        cwd="/tmp",
                        env=environment,
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(
                        result.returncode, 0, result.stdout + result.stderr
                    )
                    expected = [
                        f"{stage}|{root / build_dir}|{root / build_dir / 'firmware'}"
                        for stage in stages
                    ]
                    self.assertEqual((root / "trace").read_text().splitlines(), expected)

    def test_staging_and_cleanup_preserve_sources(self):
        for target in ("clean", "clean-all"):
            with self.subTest(target=target):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    shutil.copyfile(ROOT / "Makefile", root / "Makefile")
                    sources = (
                        "firmware/kernel/build.sh",
                        "services/devlink/src/devlink.py",
                        "runtime/Dockerfile",
                        "organizer/solve.py",
                        "organizer/keys/test-key",
                    )
                    products = (
                        "build/firmware/appliance.img",
                        "build/firmware/device-initramfs.cpio.gz",
                    )
                    for relative in sources + products:
                        path = root / relative
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(relative)
                    environment = dict(os.environ)
                    environment.pop("FIRMWARE_OUT", None)
                    subprocess.run(
                        ["make", "--old-file=build", "runtime-stage", "BUILD_DIR=build"],
                        cwd=root,
                        env=environment,
                        check=True,
                        capture_output=True,
                    )
                    for name in ("appliance.img", "device-initramfs.cpio.gz"):
                        self.assertEqual(
                            (root / "build/runtime" / name).read_bytes(),
                            (root / "build/firmware" / name).read_bytes(),
                        )
                    self.assertFalse((root / "runtime/appliance.img").exists())
                    subprocess.run(
                        ["make", target, "BUILD_DIR=build"],
                        cwd=root,
                        env=environment,
                        check=True,
                        capture_output=True,
                    )
                    for relative in sources:
                        self.assertEqual((root / relative).read_text(), relative)
                    self.assertFalse((root / "build/runtime").exists())
                    for relative in products:
                        self.assertFalse((root / relative).exists())
                    if target == "clean-all":
                        self.assertFalse((root / "build").exists())

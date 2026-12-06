#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile
import unittest


class DisplayStartupTests(unittest.TestCase):
    def test_screen_wrapper_accepts_direct_and_legacy_duration_arguments(self):
        source = Path(__file__).with_name("auo620-test.sh").read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            control = root / "backlight"
            control.touch()
            source = source.replace("/sys/class/misc/mipi-tx/device/backlight_gpio", str(control))
            source = source.replace("/dev/mipi-tx", "/dev/null")
            prefix = ('id() { echo 0; }\n'
                      'uname() { case "$1" in -m) echo riscv64;; -r) echo 5.10.4-tag-;; esac; }\n')
            script = root / "auo620-test.sh"
            script.write_text(source.replace("set -eu", "set -eu\n" + prefix, 1))
            sample = root / "sample_dsi"
            sample.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            sample.chmod(0o755)
            for arguments, seconds in ((["bars"], "30"), (["bars", "5"], "5"),
                                       (["bars", "--hardware-checked"], "30"),
                                       (["bars", "--hardware-checked", "5"], "5")):
                with self.subTest(arguments=arguments):
                    result = subprocess.run(["sh", str(script)] + arguments,
                                            text=True, capture_output=True, timeout=5)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines(),
                                     ["--auo620-test", "bars", "--seconds", seconds])
            result = subprocess.run(["sh", str(script), "bars", "5", "extra"],
                                    text=True, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("duration argument", result.stderr)

    def test_driver_boot_loading_preserves_camera_guards_and_reports_failure(self):
        sdk = Path(__file__).resolve().parents[2]
        overlay = sdk / "buildroot/board/cvitek/SG200X/overlay"
        for relative in ("etc/init.d/S00kmod", "mnt/system/ko/loadsystemko.sh"):
            source = (overlay / relative).read_text()
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                panel = root / "auo620-test.sh"
                camera = root / "gc2093-photo.ini"
                source = source.replace(". /etc/profile", ":").replace("cd /mnt/system/ko/", ":")
                source = source.replace("/opt/auo620-test/auo620-test.sh", str(panel))
                source = source.replace("/etc/gc2093-photo.ini", str(camera))
                source = source.replace("echo 3 > /proc/sys/vm/drop_caches", ":")
                for installed, fail in ((False, False), (True, False), (True, True)):
                    with self.subTest(script=relative, installed=installed, fail=fail):
                        if installed:
                            panel.touch()
                            camera.touch()
                        prefix = (
                            'insmod() { printf "LOAD %s\\n" "$*"; '
                            + ('case "$*" in *soph_mipi_tx*) return 1;; esac; ' if fail else "")
                            + 'return 0; }\ndmesg() { :; }\n')
                        result = subprocess.run(["sh", "-c", prefix + source, "startup", "start"],
                                                text=True, capture_output=True, timeout=5)
                        self.assertEqual(result.returncode, 1 if fail else 0,
                                         result.stdout + result.stderr)
                        camera_line = next(line for line in result.stdout.splitlines()
                                           if "soph_mipi_rx" in line)
                        self.assertEqual("external_sensor_clock=1 skip_sensor_reset=1" in camera_line,
                                         installed)
                        if installed:
                            self.assertIn("test_takeover=1 backlight_active=1", result.stdout)
                        else:
                            self.assertNotIn("test_takeover", result.stdout)
                        if fail:
                            self.assertIn("MIPI driver failed", result.stderr)

    def test_boot_pwm_does_not_reclaim_application_backlight(self):
        sdk = Path(__file__).resolve().parents[2]
        source = (sdk / "buildroot/board/cvitek/SG200X/overlay/etc/init.d/S04backlight").read_text()
        with tempfile.TemporaryDirectory() as directory:
            panel = Path(directory) / "panel"
            panel.touch()
            source = source.replace("/opt/auo620-test/auo620-test.sh", str(panel))
            script = 'devmem() { echo "UNEXPECTED PWM" >&2; return 1; }\n' + source
            result = subprocess.run(["sh", "-c", script, "startup", "start"],
                                    text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("controlled by the display application", result.stdout)
            self.assertNotIn("UNEXPECTED", result.stderr)


if __name__ == "__main__":
    unittest.main()

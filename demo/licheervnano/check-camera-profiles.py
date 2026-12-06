#!/usr/bin/env python3
from pathlib import Path
import subprocess
import tempfile
import unittest


DIRECTORY = Path(__file__).resolve().parent
SDK = DIRECTORY.parents[1]


class CameraProfileTests(unittest.TestCase):
    def test_sensor_config_rejects_wrong_clock_reset_or_csi_profile(self):
        harness = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "sample_comm.h"
#include "camera_sensor_profile.h"
int main(void) {
    SAMPLE_INI_CFG_S config = {0};
    config.devNum = 1;
    config.enSnsType[0] = GCORE_GC2093_MIPI_2M_30FPS_10BIT;
    config.s16SwitchGpio[0] = -1;
    config.s32SnsI2cAddr[0] = 55;
    assert(camera_sensor_config(&config, 1, 1) == 0);
    assert(camera_sensor_config(&config, 1, 0) == -1);
    assert(camera_sensor_config(&config, -1, 1) == -1);
    config.enSnsType[0] = OV_OS04A10_MIPI_4M_1440P_30FPS_12BIT;
    config.s32SnsI2cAddr[0] = 54;
    config.s32BusId[0] = 4;
    const CVI_S16 lanes[5] = {2, 1, 3, 0, 4};
    memcpy(config.as16LaneId[0], lanes, sizeof(lanes));
    assert(camera_sensor_config(&config, 1, 0) == 0);
    assert(camera_sensor_config(&config, 1, 1) == -1);
    assert(camera_sensor_config(&config, 1, -1) == -1);
    config.as16LaneId[0][4] = -1;
    assert(camera_sensor_config(&config, 1, 0) == -1);
    config.as16LaneId[0][4] = 4;
    config.stMclkAttr[0].bMclkEn = 1;
    assert(camera_sensor_config(&config, 1, 0) == -1);
    return 0;
}
"""
        includes = [
            "middleware/v2/include", "middleware/v2/include/isp/sg200x",
            "middleware/v2/sample/common", "middleware/v2/sample/sensor_test",
            "osdrv/interdrv/v2/include/common/uapi",
            "osdrv/interdrv/v2/include/chip/mars/uapi",
        ]
        with tempfile.TemporaryDirectory() as temporary:
            source, executable = Path(temporary) / "test.c", Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror",
                            *["-I" + str(SDK / path) for path in includes],
                            str(source), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True, capture_output=True)

    def test_driver_switch_is_idempotent_and_reports_reload_failure(self):
        source = (DIRECTORY / "camera-setup").read_text()
        with tempfile.TemporaryDirectory() as temporary:
            parameters = Path(temporary) / "parameters"
            parameters.mkdir()
            (parameters / "external_sensor_clock").write_text("Y\n")
            script = source.replace("/sys/module/soph_mipi_rx/parameters", str(parameters))
            functions = (
                'rmmod() { echo "reload $*"; }\n'
                'insmod() { echo "insert $*"; }\n'
                'devmem() { echo "mux $*"; }\n'
            )
            for current, reload in (("Y", True), ("N", False)):
                (parameters / "skip_sensor_reset").write_text(current + "\n")
                result = subprocess.run(["sh", "-c", functions + script, "test", "os04a10"],
                                        check=True, text=True, capture_output=True)
                self.assertEqual("reload soph_mipi_rx" in result.stdout, reload)
                if reload:
                    self.assertIn("skip_sensor_reset=0", result.stdout)
            (parameters / "skip_sensor_reset").write_text("Y\n")
            result = subprocess.run(
                ["sh", "-c", functions + "rmmod() { return 1; }\n" + script,
                 "test", "os04a10"], text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Camera profile:", result.stdout)

    def test_boot_loader_restores_os04a10_without_changing_gc2093_protection(self):
        loader = (SDK / "buildroot/board/cvitek/SG200X/overlay/mnt/system/ko/loadsystemko.sh").read_text()
        start = loader.index("if [ -r /etc/camera-model ]")
        block = loader[start:loader.index("\nfi", start) + 3]
        with tempfile.TemporaryDirectory() as temporary:
            model = Path(temporary) / "model"
            config = Path(temporary) / "config"
            config.write_text("[sensor]\n")
            block = block.replace("/etc/camera-model", str(model)).replace(
                "/etc/gc2093-photo.ini", str(config))
            for selection, reset in (("os04a10", 0), ("gc2093", 1)):
                model.write_text(selection + "\n")
                result = subprocess.run(
                    ["sh", "-c", 'insmod() { echo "$*"; }\n' + block],
                    check=True, text=True, capture_output=True)
                self.assertIn(f"external_sensor_clock=1 skip_sensor_reset={reset}", result.stdout)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest


class LVGLDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = Path(__file__).resolve().parent / "lvgl-demo"
        sdk = cls.directory.parents[2]
        cls.output = sdk / "install/soc_sg2002_licheervnano_sd/development/lvgl-host-test"
        cls.lvgl = sdk / "install/soc_sg2002_licheervnano_sd/development/lvgl-cache/lvgl-8.3.11"
        subprocess.run(["make", "-s", "-j2", "HOST_TEST=1", "CC=cc", "AR=ar",
                        "OUT=" + str(cls.output)], cwd=cls.directory, check=True)

    def test_animation_renders_and_rejects_invalid_launches(self):
        executable = str(self.output / "lvgl-demo")
        result = subprocess.run([executable, "--headless", "--seconds", "1"],
                                text=True, capture_output=True, timeout=5, check=True)
        match = re.search(r"Rendered frames: (\d+); checksum: ([0-9a-f]+)", result.stdout)
        self.assertIsNotNone(match, result.stdout)
        self.assertGreater(int(match[1]), 10)
        self.assertNotEqual(int(match[2], 16), 0)
        for arguments in ([], ["--headless"], ["--headless", "--seconds", "0"],
                          ["--headless", "--seconds", "601"], ["--seconds"],
                          ["--hardware-checked"]):
            result = subprocess.run([executable] + arguments, text=True, capture_output=True, timeout=2)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)

    def test_partial_flush_preserves_stride_and_rgb_order(self):
        harness = """
#define LVGL_HEADLESS_BUILD
#define main demo_main
#include "main.c"
#undef main
#include <assert.h>
int main(void) {
    lv_init();
    lv_disp_draw_buf_t buffer;
    lv_disp_drv_t driver;
    lv_disp_draw_buf_init(&buffer, draw_pixels, NULL, WIDTH * 64);
    lv_disp_drv_init(&driver);
    driver.draw_buf = &buffer;
    headless = true;
    memset(framebuffer, 0x55, sizeof(framebuffer));
    lv_color_t pixels[] = {lv_color_hex(0xff0000), lv_color_hex(0x00ff00),
                           lv_color_hex(0x0000ff), lv_color_hex(0xffffff)};
    lv_area_t area = {.x1 = 1, .y1 = 2, .x2 = 2, .y2 = 3};
    flush(&driver, &area, pixels);
    const uint8_t row1[] = {255,0,0,0,255,0}, row2[] = {0,0,255,255,255,255};
    assert(memcmp(framebuffer + 2 * STRIDE + 3, row1, 6) == 0);
    assert(memcmp(framebuffer + 3 * STRIDE + 3, row2, 6) == 0);
    assert(framebuffer[2 * STRIDE + 2] == 0x55);
    assert(framebuffer[2 * STRIDE + 9] == 0x55);
    assert(framebuffer[3 * STRIDE + WIDTH * 3] == 0x55);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "test.c"
            executable = Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-DLV_CONF_INCLUDE_SIMPLE",
                            "-I" + str(self.directory), "-I" + str(self.lvgl), str(source),
                            str(self.directory / "lv_port_tick.c"),
                            str(self.output / "liblvgl.a"), "-lm", "-lpthread", "-o", str(executable)],
                           check=True, capture_output=True, timeout=15)
            subprocess.run([str(executable)], check=True, timeout=5)

    def test_official_benchmark_completes_all_scenes_and_builds_summary(self):
        harness = """
#define LVGL_HEADLESS_BUILD
#define main demo_main
#include "main.c"
#undef main
#include <assert.h>
static uint64_t simulated_time;
uint64_t lv_port_tick_ms(void) { return simulated_time; }
int main(void) {
    lv_init();
    lv_disp_draw_buf_t buffer;
    lv_disp_drv_t driver;
    lv_disp_draw_buf_init(&buffer, draw_pixels, NULL, WIDTH * 64);
    lv_disp_drv_init(&driver);
    driver.hor_res = WIDTH;
    driver.ver_res = HEIGHT;
    driver.draw_buf = &buffer;
    driver.flush_cb = flush;
    assert(lv_disp_drv_register(&driver));
    lv_demo_benchmark_set_finished_cb(benchmark_completed);
    lv_demo_benchmark();
    for (int i = 0; i < 2000 && !benchmark_finished; i++) {
        simulated_time += 100;
        lv_timer_handler();
    }
    assert(benchmark_finished && frames > 50);
    lv_obj_t *title = lv_obj_get_child(lv_scr_act(), 0);
    assert(strncmp(lv_label_get_text(title), "Weighted FPS:", 13) == 0);
    lv_demo_benchmark_close();
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "test.c"
            executable = Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-DLV_CONF_INCLUDE_SIMPLE",
                            "-I" + str(self.directory), "-I" + str(self.lvgl), str(source),
                            str(self.output / "liblvgl.a"), "-lm", "-lpthread", "-o", str(executable)],
                           check=True, capture_output=True, timeout=15)
            result = subprocess.run([str(executable)], check=True, text=True,
                                    capture_output=True, timeout=30)
            self.assertIn("Official benchmark completed", result.stdout)
            self.assertNotIn("[Warn]", result.stdout + result.stderr)
            self.assertNotIn("[Error]", result.stdout + result.stderr)

    def test_refresh_monitor_measures_time_spent_inside_flush(self):
        harness = """
#define _POSIX_C_SOURCE 200809L
#include "lvgl.h"
#include <assert.h>
#include <time.h>
static lv_color_t pixels[64 * 64];
static uint32_t measured;
static void delayed_flush(lv_disp_drv_t *driver, const lv_area_t *area, lv_color_t *colors) {
    struct timespec wait = {.tv_nsec = 25000000};
    assert(nanosleep(&wait, NULL) == 0);
    lv_disp_flush_ready(driver);
}
static void monitor(lv_disp_drv_t *driver, uint32_t elapsed, uint32_t count) {
    measured = elapsed;
}
int main(void) {
    lv_init();
    lv_disp_draw_buf_t buffer;
    lv_disp_drv_t driver;
    lv_disp_draw_buf_init(&buffer, pixels, NULL, 64 * 64);
    lv_disp_drv_init(&driver);
    driver.hor_res = driver.ver_res = 64;
    driver.draw_buf = &buffer;
    driver.flush_cb = delayed_flush;
    driver.monitor_cb = monitor;
    lv_disp_t *display = lv_disp_drv_register(&driver);
    assert(display);
    lv_refr_now(display);
    assert(measured >= 20);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "test.c"
            executable = Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                            "-DLV_CONF_INCLUDE_SIMPLE", "-I" + str(self.directory),
                            "-I" + str(self.lvgl), str(source), str(self.directory / "lv_port_tick.c"),
                            str(self.output / "liblvgl.a"), "-lm", "-lpthread", "-o", str(executable)],
                           check=True, capture_output=True, timeout=15)
            subprocess.run([str(executable)], check=True, timeout=5)

    def test_display_pool_owns_vb_reference_and_cleans_up_failures(self):
        source = (self.directory.parent / "auo620-display.c").read_text()
        start = source.split("static int display_pool_start(void)", 1)[1].split(
            "\nint auo620_display_start(", 1)[0]
        initialize = source.split(
            "/* Hold a reference without replacing another application's global pools. */", 1
        )[1].split("    VO_PUB_ATTR_S current;", 1)[0]
        stop = source.split("int auo620_display_blank(void)", 1)[1]
        harness = """
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>
#define CVI_SUCCESS 0
#define VB_INVALID_POOLID (-1)
#define VB_REMAP_MODE_NONE 0
#define FRAME_BYTES 2785280
#define PIXEL_FORMAT_RGB_888 0
static int format = PIXEL_FORMAT_RGB_888;
typedef unsigned char CVI_U8;
typedef struct {
    unsigned int u32BlkSize, u32BlkCnt;
    int enRemapMode;
    char acName[32];
} VB_POOL_CONFIG_S;
struct cmd_info_s { int devno, data_type, cmd_size; void *cmd; };
static int pool = VB_INVALID_POOLID, panel_fd = -1, lock_fd = -1;
static bool sys_ready, vb_ready, panel_owned, vo_ready, layer_ready, channel_ready;
static int references, init_error, pool_error, destroyed;
static int CVI_VB_Init(void) {
    if (init_error) return -1;
    references++;
    return 0;
}
static int CVI_VB_CreatePool(VB_POOL_CONFIG_S *config) {
    assert(references > 0);
    assert(config->u32BlkSize == FRAME_BYTES && config->u32BlkCnt == 4);
    return pool_error ? VB_INVALID_POOLID : 7;
}
static int CVI_VB_DestroyPool(int id) {
    assert(id == 7 && references > 0);
    destroyed++;
    return 0;
}
static int CVI_VB_Exit(void) { assert(references > 0); references--; return 0; }
static int CVI_SYS_Exit(void) { return 0; }
static int backlight(int value) { return value; }
static int CVI_VO_DisableChn(int dev, int chn) { return dev + chn; }
static int CVI_VO_DisableVideoLayer(int layer) { return layer; }
static int CVI_VO_Disable(int dev) { return dev; }
static int mipi_tx_send_cmd(int fd, struct cmd_info_s *command) {
    (void)command; return fd;
}
static int mipi_tx_disable(int fd) { return fd; }
#define SDK(call) (call)
"""
        harness += "\nstatic int display_pool_start(void)" + start
        harness += "\nstatic int display_start(void) {" + initialize + "\nreturn 0;\n}\n"
        harness += "\nint auo620_display_blank(void)" + stop
        harness += """
static void reset(void) {
    pool = VB_INVALID_POOLID;
    vb_ready = false;
    init_error = pool_error = destroyed = 0;
}
int main(void) {
    for (int camera = 0; camera <= 1; camera++) {
        reset();
        references = camera;
        assert(display_start() == 0);
        assert(references == camera + 1);
        assert(auo620_display_stop() == 0);
        assert(destroyed == 1 && references == camera);
    }
    reset();
    references = 0;
    init_error = 1;
    assert(display_start() == -1);
    assert(auo620_display_stop() == 0);
    assert(!vb_ready && references == 0 && destroyed == 0);
    reset();
    pool_error = 1;
    assert(display_start() == -1);
    assert(auo620_display_stop() == 0);
    assert(references == 0 && destroyed == 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "test.c"
            executable = Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(source),
                            "-o", str(executable)], check=True, capture_output=True, timeout=15)
            subprocess.run([str(executable)], check=True, capture_output=True, timeout=5)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("debugfs"),
                         "ext4 tools are required for optional demo image injection")
    def test_image_payload_contains_vo_fix_and_optional_static_demo(self):
        sdk = self.directory.parents[2]
        source = (self.directory.parent / "package-auo620-test.sh").read_text()
        marker = 'if [[ "$LVGL_DEMO" == 1 ]]; then\n    demo='
        block = marker + source.split(marker, 1)[1].split("\nfi", 1)[0] + "\nfi"
        vo_marker = "debugfs -w -R 'rm /mnt/system/ko/soph_vo.ko'"
        vo_end = 'cmp "$vo_module" "$work/vo-readback.ko"'
        vo_block = vo_marker + source.split(vo_marker, 1)[1].split(vo_end, 1)[0] + vo_end
        defaults = "camera=" + source.split("camera=", 1)[1].split("\noutput=", 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "tree"
            (tree / "opt").mkdir(parents=True)
            old_demo = tree / "opt/lvgl-demo"
            old_demo.mkdir()
            for name in ("lvgl-demo", "LVGL-LICENCE.txt"):
                (old_demo / name).write_bytes(b"old demo payload")
            modules = tree / "mnt/system/ko"
            modules.mkdir(parents=True)
            (modules / "soph_vo.ko").write_bytes(b"old VO module")
            rootfs = root / "root.ext4"
            with rootfs.open("wb") as file:
                file.truncate(8 * 1024 * 1024)
            subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(tree), str(rootfs)],
                           check=True, capture_output=True, timeout=5)
            prefix = (f'sdk="{sdk}"\nwork="{root}"\nrootfs="{rootfs}"\n'
                      f'package_dir="{root}/package"\n' + defaults + "\n"
                      f'vo_module="{sdk}/osdrv/interdrv/v2/vo/soph_vo.ko"\n')
            env = dict(os.environ)
            for name in ("LVGL_DEMO", "GC2093_CAMERA_TEST"):
                env.pop(name, None)
            result = subprocess.run(["bash", "-c", "set -euo pipefail\n" + prefix + vo_block + "\n" + block],
                                    env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((root / "vo-readback.ko").read_bytes(),
                             (sdk / "osdrv/interdrv/v2/vo/soph_vo.ko").read_bytes())
            for name in ("lvgl-demo", "LVGL-LICENCE.txt"):
                extracted = root / name
                subprocess.run(["debugfs", "-R", f"dump /opt/lvgl-demo/{name} {extracted}", str(rootfs)],
                               check=True, capture_output=True, timeout=5)
                expected = sdk / "install/soc_sg2002_licheervnano_sd/development/lvgl-demo" / name
                self.assertEqual(extracted.read_bytes(), expected.read_bytes())
            info = subprocess.check_output(
                ["debugfs", "-R", "stat /opt/lvgl-demo/lvgl-demo", str(rootfs)], text=True)
            self.assertIn("Mode:  0755", info)
            subprocess.run(["e2fsck", "-fn", str(rootfs)], check=True, capture_output=True, timeout=5)


if __name__ == "__main__":
    unittest.main()

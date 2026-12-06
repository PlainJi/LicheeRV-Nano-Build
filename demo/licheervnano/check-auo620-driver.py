#!/usr/bin/env python3
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("cc"), "A native C compiler is needed for display driver regressions")
class DisplayDriverTests(unittest.TestCase):
    def run_driver(self, body, additional=""):
        sdk = Path(__file__).resolve().parents[2]
        directory = sdk / "osdrv/interdrv/v2/vpss/chip/mars"
        source = (directory / "scaler.c").read_text()
        header = (directory / "scaler.h").read_text()
        functions = []
        for name, signature in (
            ("sclr_disp_set_pattern", "void sclr_disp_set_pattern("),
            ("sclr_dsi_dcs_read_buffer", "int sclr_dsi_dcs_read_buffer("),
            ("sclr_disp_enable_window_bgcolor", "void sclr_disp_enable_window_bgcolor("),
        ):
            functions.append(signature + source.split(signature, 1)[1].split(
                "EXPORT_SYMBOL_GPL(" + name + ")", 1)[0])
        enums = "\n".join(re.search(r"enum " + name + r"\s*\{.*?\};", header, re.S).group()
                          for name in ("sclr_disp_pat_type", "sclr_disp_pat_color"))
        harness = """
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <signal.h>
#include <unistd.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define pr_err(...) ((void)0)
enum { REG_SCL_DISP_PAT_CFG, REG_SCL_DISP_PAT_COLOR0, REG_SCL_DISP_PAT_COLOR1,
       REG_SCL_DISP_PAT_COLOR2, REG_SCL_DISP_PAT_COLOR3, REG_SCL_DISP_PAT_COLOR4,
       REG_SCL_DISP_CFG, REG_SCL_DSI_ESC, REG_SCL_DSI_ESC_RX0, REG_SCL_DSI_ESC_RX1 };
enum { SCLR_DSI_MODE_HS = 1, SCLR_DSI_MODE_ESC = 2 };
enum { GEN_READ_SP1 = 1, DCS_READ_SP1, GEN_READ_SP2, DCS_READ_SP2,
       GEN_READ_LP, DCS_READ_LP, ACK_WR };
static uintptr_t reg_base;
static u32 registers[16];
static int bta_result, receive_reads;
static void _reg_write_mask(uintptr_t reg, u32 mask, u32 value) {
    registers[reg] = (registers[reg] & ~mask) | (value & mask);
}
static void _reg_write(uintptr_t reg, u32 value) { registers[reg] = value; }
static u32 _reg_read(uintptr_t reg) { receive_reads++; return registers[reg]; }
static int sclr_dsi_get_mode(void) { return 0; }
static void sclr_dsi_short_packet(u8 di, u8 *data, int size, int bta) {}
static void sclr_dsi_set_mode(int mode) {}
static int _dsi_chk_and_clean_mode(int mode) { return bta_result; }
""" + enums + "\n" + "\n".join(functions) + additional + "\nint main(void) {\n" + body + "\nreturn 0;\n}\n"
        with tempfile.TemporaryDirectory(prefix="auo620-driver-check-") as temporary:
            source_path = Path(temporary) / "check.c"
            executable = Path(temporary) / "check"
            source_path.write_text(harness)
            result = subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                                     "-Wno-unused-parameter", "-Wno-sign-compare",
                                     str(source_path), "-o", str(executable)],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(executable)], check=True, timeout=5)

    def test_custom_black_clears_preceding_full_intensity_pattern(self):
        self.run_driver("""
u16 black[3] = {0, 0, 0}, color[3] = {0x30, 0x60, 0x90};
sclr_disp_set_pattern(SCL_PAT_TYPE_FULL, SCL_PAT_COLOR_BLUE, black);
assert(registers[REG_SCL_DISP_PAT_COLOR0] == 0x03ff03ff);
sclr_disp_set_pattern(SCL_PAT_TYPE_FULL, SCL_PAT_COLOR_USR, black);
assert((registers[REG_SCL_DISP_PAT_COLOR0] & 0x03ff03ff) == 0);
assert((registers[REG_SCL_DISP_PAT_COLOR1] & 0x3ff) == 0);
sclr_disp_set_pattern(SCL_PAT_TYPE_FULL, SCL_PAT_COLOR_USR, color);
assert((registers[REG_SCL_DISP_PAT_COLOR0] & 0x03ff03ff) == 0x00600030);
assert((registers[REG_SCL_DISP_PAT_COLOR1] & 0x3ff) == 0x90);
""")

    def test_bta_timeout_is_not_success_or_a_read_of_stale_data(self):
        self.run_driver("""
u8 data[3] = {0xaa, 0xbb, 0xcc};
bta_result = -1;
assert(sclr_dsi_dcs_read_buffer(0x06, 0x04, data, sizeof(data)) == -ETIMEDOUT);
assert(receive_reads == 0);
assert(data[0] == 0xaa && data[1] == 0xbb && data[2] == 0xcc);
""")

    def test_pattern_after_lvgl_unmasks_window_and_cleans_up_on_failure(self):
        sdk = Path(__file__).resolve().parents[2]
        sample = (sdk / "middleware/v2/sample/mipi_tx/sample_dsi.c").read_text()
        block = sample.split("static int auo620_test(void)", 1)[1].split(
            "signal(SIGINT, auo620_signal_handler);", 1)[1].split("CVI_SYS_Exit();", 1)[0]
        additional = """
enum { CVI_SUCCESS = 0, VO_PAT_COLORBAR = 0, VO_PAT_BLACK = 1 };
static int fd, visible, enabled, disabled, exited, fail_enable, fail_black;
static volatile int auo620_stop;
static unsigned int auo620_test_seconds;
static const char *auo620_test_mode = "bars";
static void auo620_signal_handler(int value) {}
static int CVI_VO_EnableVideoLayer(int layer) {
    if (fail_enable) return -1;
    sclr_disp_enable_window_bgcolor(false);
    enabled++;
    return 0;
}
static int CVI_VO_DisableVideoLayer(int layer) {
    sclr_disp_enable_window_bgcolor(true);
    disabled++;
    return 0;
}
static int CVI_VO_ShowPattern(int dev, int pattern) {
    u16 black[3] = {0};
    if (pattern == VO_PAT_BLACK && fail_black) return -1;
    sclr_disp_set_pattern(pattern == VO_PAT_COLORBAR ? SCL_PAT_TYPE_SNOW : SCL_PAT_TYPE_FULL,
                          SCL_PAT_COLOR_USR, black);
    return 0;
}
static int mipi_tx_enable(int descriptor) { return 0; }
static int auo620_backlight(int level) {
    if (level) visible = !(registers[REG_SCL_DISP_PAT_CFG] & 0x20);
    return 0;
}
static int auo620_shutdown(void) { return 0; }
static int CVI_SYS_Exit(void) { exited++; return 0; }
static int run_pattern(void) {
    bool layer_ready = false;
    int pattern = VO_PAT_COLORBAR, result = -1;
    signal(SIGINT, auo620_signal_handler);
""" + block + """
    CVI_SYS_Exit();
    return result;
}
"""
        self.run_driver("""
sclr_disp_enable_window_bgcolor(true);
assert(run_pattern() == 0);
assert(visible && enabled == 1 && disabled == 1 && exited == 1);
assert(registers[REG_SCL_DISP_PAT_CFG] & 0x20);
fail_black = 1;
assert(run_pattern() == -1);
assert(disabled == 2 && exited == 2);
fail_enable = 1;
visible = 0;
assert(run_pattern() == -1);
assert(!visible && disabled == 2 && exited == 3);
""", additional)

    def test_each_vo_open_has_context_and_maps_while_camera_is_open(self):
        sdk = Path(__file__).resolve().parents[2]
        source = (sdk / "osdrv/interdrv/v2/vo/chip/mars/vo.c").read_text()
        functions = ("int vo_open(" + source.split("int vo_open(", 1)[1].split(
            "void _vo_sdk_release(", 1)[0] +
            "int vo_mmap(" + source.split("int vo_mmap(", 1)[1].split(
                "unsigned int vo_poll(", 1)[0])
        harness = """
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdbool.h>
struct cdev { int unused; };
struct cvi_vo_dev { struct cdev cdev; void *clk_sc_top, *clk_disp, *shared_mem; };
struct inode { struct cdev *i_cdev; };
struct file { void *private_data; };
struct vm_area_struct { unsigned long vm_start, vm_end, vm_pgoff, vm_page_prot; };
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
enum { PAGE_SHIFT = 12, PAGE_SIZE = 4096, VO_SHARE_MEM_SIZE = 4096 };
static int dev_open_cnt, smooth, clock_calls, init_calls, map_calls, map_error;
static int atomic_read(int *count) { return *count; }
static void atomic_inc(int *count) { ++*count; }
static void clk_prepare_enable(void *clock) { clock_calls++; }
static void _vo_sw_init(struct cvi_vo_dev *dev) { init_calls++; }
static void sclr_disp_reg_shadow_sel(bool value) {}
static void sclr_disp_set_cfg(void *cfg) {}
static void *sclr_disp_get_cfg(void) { return NULL; }
static void sclr_disp_cfg_setup_from_reg(void) {}
static unsigned long virt_to_pfn(void *ptr) { return (unsigned long)ptr >> PAGE_SHIFT; }
static int remap_pfn_range(struct vm_area_struct *vma, unsigned long start,
                          unsigned long pfn, unsigned long size, unsigned long prot) {
    map_calls++;
    return map_error;
}
""" + functions + """
int main(void) {
    char shared[VO_SHARE_MEM_SIZE];
    struct cvi_vo_dev dev = {.clk_sc_top = shared, .clk_disp = shared, .shared_mem = shared};
    struct inode inode = {.i_cdev = &dev.cdev};
    struct file camera = {0}, display = {0}, invalid = {0};
    struct vm_area_struct vma = {.vm_start = 4096, .vm_end = 8192};
    assert(vo_open(&inode, &camera) == 0);
    assert(vo_open(&inode, &display) == 0);
    assert(camera.private_data == &dev && display.private_data == &dev);
    assert(dev_open_cnt == 2 && clock_calls == 2 && init_calls == 1);
    assert(vo_mmap(&camera, &vma) == 0);
    assert(vo_mmap(&display, &vma) == 0);
    assert(map_calls == 2);
    assert(vo_mmap(&invalid, &vma) == -ENODEV);
    dev.shared_mem = NULL;
    assert(vo_mmap(&display, &vma) == -ENODEV);
    dev.shared_mem = shared;
    map_error = 1;
    assert(vo_mmap(&display, &vma) == -EAGAIN);
    return 0;
}
"""
        with tempfile.TemporaryDirectory(prefix="auo620-vo-check-") as temporary:
            path = Path(temporary) / "check.c"
            executable = Path(temporary) / "check"
            path.write_text(harness)
            result = subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                                     "-Wno-unused-parameter", "-Wno-sign-compare",
                                     str(path), "-o", str(executable)],
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(executable)], check=True, timeout=5)


if __name__ == "__main__":
    unittest.main()

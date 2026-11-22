#!/usr/bin/env python3
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("cc"), "A native C compiler is needed for display driver regressions")
class DisplayDriverTests(unittest.TestCase):
    def run_driver(self, body):
        sdk = Path(__file__).resolve().parents[1]
        directory = sdk / "osdrv/interdrv/v2/vpss/chip/mars"
        source = (directory / "scaler.c").read_text()
        header = (directory / "scaler.h").read_text()
        functions = []
        for name, signature in (
            ("sclr_disp_set_pattern", "void sclr_disp_set_pattern("),
            ("sclr_dsi_dcs_read_buffer", "int sclr_dsi_dcs_read_buffer("),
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
""" + enums + "\n" + "\n".join(functions) + "\nint main(void) {\n" + body + "\nreturn 0;\n}\n"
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


if __name__ == "__main__":
    unittest.main()

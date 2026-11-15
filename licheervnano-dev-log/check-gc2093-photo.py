#!/usr/bin/env python3
import configparser
import subprocess
import tempfile
from pathlib import Path


sdk = Path(__file__).resolve().parents[1]
config = configparser.ConfigParser()
config.read(sdk / "licheervnano-dev-log/gc2093-photo.ini")
assert config.getint("source", "dev_num") == 1
assert config.getint("sensor", "sns_i2c_addr") == 55
assert config.getint("sensor", "mclk_en") == 0
assert config.getint("sensor", "switch_gpio") == -1
assert [int(value) for value in config["sensor"]["lane_id"].split(",")] == [2, 4, 3, -1, -1]
source = (sdk / "middleware/v2/sample/sensor_test/sensor_test.c").read_text()
save_start = source.index("static unsigned char gc2093_byte(")
save_code = source[save_start:source.index("static int gc2093_vpss_start(", save_start)]
harness = r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#define CVI_SUCCESS 0
#define PIXEL_FORMAT_YUV_PLANAR_420 0
#define PIXEL_FORMAT_NV21 1
#define COMPRESS_MODE_NONE 0
typedef struct {
    int enPixelFormat, enCompressMode;
    unsigned int u32Width, u32Height, u32Stride[3], u32Length[3];
    uint64_t u64PhyAddr[3];
} VIDEO_FRAME_S;
typedef struct { VIDEO_FRAME_S stVFrame; } VIDEO_FRAME_INFO_S;
static int gc2093_photo_stop;
static void *CVI_SYS_Mmap(uint64_t address, unsigned int length) {
    (void)length; return (void *)(uintptr_t)address;
}
static int CVI_SYS_IonInvalidateCache(uint64_t address, void *pointer, unsigned int length) {
    (void)address; (void)pointer; (void)length; return 0;
}
static int CVI_SYS_Munmap(void *pointer, unsigned int length) {
    (void)pointer; (void)length; return 0;
}
'''
harness += save_code
harness += r'''
int main(int argc, char **argv) {
    VIDEO_FRAME_INFO_S frame = {0};
    VIDEO_FRAME_S *video = &frame.stVFrame;
    unsigned char *buffers[3];
    unsigned int plane, line, column;
    int result;
    int semiplanar;
    if (argc != 3) return 2;
    semiplanar = strcmp(argv[2], "nv21") == 0 || strcmp(argv[2], "nv21-red") == 0;
    video->enPixelFormat = semiplanar ? PIXEL_FORMAT_NV21 : PIXEL_FORMAT_YUV_PLANAR_420;
    video->u32Width = 1920;
    video->u32Height = 1080;
    for (plane = 0; plane < 3; plane++) {
        unsigned int width = plane == 0 || (semiplanar && plane == 1) ? 1920 : 960;
        unsigned int height = plane == 0 ? 1080 : 540;
        video->u32Stride[plane] = width + 8;
        video->u32Length[plane] = (width + 8) * height;
        buffers[plane] = malloc(video->u32Length[plane]);
        if (!buffers[plane]) return 2;
        memset(buffers[plane], 0xaa, video->u32Length[plane]);
        for (line = 0; line < height; line++)
            memset(buffers[plane] + line * video->u32Stride[plane], plane == 0 ? 16 : 128, width);
        if (strcmp(argv[2], "nv21-red") == 0) {
            for (line = 0; line < height; line++) {
                if (plane == 0)
                    memset(buffers[plane] + line * video->u32Stride[plane], 82, width);
                else if (plane == 1)
                    for (column = 0; column < width; column += 2) {
                        buffers[plane][line * video->u32Stride[plane] + column] = 240;
                        buffers[plane][line * video->u32Stride[plane] + column + 1] = 90;
                    }
            }
        }
        video->u64PhyAddr[plane] = (uint64_t)(uintptr_t)buffers[plane];
    }
    if (strcmp(argv[2], "short") == 0) video->u32Length[1] = 1;
    if (strcmp(argv[2], "interrupt") == 0) gc2093_photo_stop = 1;
    result = gc2093_save_ppm(argv[1], &frame);
    for (plane = 0; plane < 3; plane++) free(buffers[plane]);
    return result == 0 ? 0 : 1;
}
'''
with tempfile.TemporaryDirectory(prefix="gc2093-photo-check-") as directory:
    temporary = Path(directory)
    harness_source = temporary / "save_test.c"
    executable = temporary / "save_test"
    harness_source.write_text(harness)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", str(harness_source), "-o", str(executable)], check=True)
    image = temporary / "black.ppm"
    subprocess.run([str(executable), str(image), "black"], check=True)
    header = b"P6\n1920 1080\n255\n"
    data = image.read_bytes()
    assert data == header + bytes(1920 * 1080 * 3), "PPM pixels or stride handling incorrect"
    assert subprocess.run([str(executable), str(image), "black"]).returncode != 0
    assert image.read_bytes() == data, "Existing photo was overwritten"
    for mode, pixels in (("nv21", bytes(1920 * 1080 * 3)),
                         ("nv21-red", b"\xff\x01\x00" * (1920 * 1080))):
        captured = temporary / (mode + ".ppm")
        subprocess.run([str(executable), str(captured), mode], check=True)
        assert captured.read_bytes() == header + pixels, "NV21 chroma order or stride incorrect"
    for mode in ("short", "interrupt"):
        failed = temporary / (mode + ".ppm")
        assert subprocess.run([str(executable), str(failed), mode]).returncode != 0
        assert not failed.exists(), "Failed photo was left behind"
print("PASS: decimal I2C configuration, CSI mapping, planar/NV21 pixels/stride, no overwrite and failure cleanup")
print("No sensor communication, RESET voltage or physical frame acquisition has been tested.")
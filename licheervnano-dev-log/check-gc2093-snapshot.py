#!/usr/bin/env python3
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import subprocess
import tempfile


sdk = Path(__file__).resolve().parents[1]
harness = r'''
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/time.h>
#include <unistd.h>
#include "cvi_venc.h"
#include "cvi_vpss.h"
#include "cvi_sys.h"
static const char *mode;
static bool held, created, receiving, acquired, configured;
static unsigned int frame_gets, frame_releases;
static volatile sig_atomic_t stopping;
static unsigned char jpeg[] = {0xaa, 0xff, 0xd8, 'j', 'p', 'e', 'g', 0xff, 0xd9};
static int gc2093_sdk_check(CVI_S32 code, const char *operation) {
    if (code) fprintf(stderr, "%s: %x\n", operation, (unsigned int)code);
    return code;
}
CVI_S32 CVI_SYS_GetCurPTS(CVI_U64 *pts) { *pts = 100; return 0; }
CVI_S32 CVI_VPSS_GetChnFrame(VPSS_GRP group, VPSS_CHN channel, VIDEO_FRAME_INFO_S *frame, CVI_S32 timeout) {
    if (group || channel || timeout > 200 || held) abort();
    frame_gets++;
    held = true;
    memset(frame, 0, sizeof(*frame));
    frame->stVFrame.u64PTS = frame_gets == 1 || !strcmp(mode, "stale") ? 90 : 110;
    frame->stVFrame.u32Width = !strcmp(mode, "dimensions") ? 0 : 1920;
    frame->stVFrame.u32Height = 1080;
    frame->stVFrame.enPixelFormat = PIXEL_FORMAT_NV21;
    frame->stVFrame.enCompressMode = COMPRESS_MODE_NONE;
    return 0;
}
CVI_S32 CVI_VPSS_ReleaseChnFrame(VPSS_GRP group, VPSS_CHN channel, const VIDEO_FRAME_INFO_S *frame) {
    (void)group; (void)channel; (void)frame;
    if (!held) abort();
    held = false; frame_releases++; return 0;
}
CVI_S32 CVI_VENC_GetModParam(VENC_PARAM_MOD_S *param) {
    if (param->enVencModType != MODTYPE_JPEGE) abort();
    return 0;
}
CVI_S32 CVI_VENC_SetModParam(const VENC_PARAM_MOD_S *param) {
    if (param->stJpegeModParam.enJpegeFormat != JPEGE_FORMAT_CUSTOM ||
        param->stJpegeModParam.JpegMarkerOrder[0] != JPEGE_MARKER_SOI ||
        param->stJpegeModParam.JpegMarkerOrder[4] != JPEGE_MARKER_BUTT) abort();
    return !strcmp(mode, "module-error") ? -1 : 0;
}
CVI_S32 CVI_VENC_CreateChn(VENC_CHN channel, const VENC_CHN_ATTR_S *attr) {
    if (channel != 1 || created || attr->stVencAttr.enType != PT_JPEG ||
        attr->stVencAttr.u32PicWidth != 1920 || attr->stVencAttr.u32PicHeight != 1080) abort();
    if (!strcmp(mode, "create-error")) return -1;
    created = true; configured = false; return 0;
}
CVI_S32 CVI_VENC_GetChnParam(VENC_CHN channel, VENC_CHN_PARAM_S *param) {
    (void)channel; memset(param, 0, sizeof(*param)); return 0;
}
CVI_S32 CVI_VENC_SetChnParam(VENC_CHN channel, const VENC_CHN_PARAM_S *param) {
    if (channel != 1 || param->stCropCfg.stRect.u32Width != 1920 ||
        param->stCropCfg.stRect.u32Height != 1080 ||
        param->stFrameRate.s32SrcFrmRate != 30 || param->stFrameRate.s32DstFrmRate != 30) abort();
    configured = true; return 0;
}
CVI_S32 CVI_VENC_GetJpegParam(VENC_CHN channel, VENC_JPEG_PARAM_S *param) {
    (void)channel; memset(param, 0, sizeof(*param)); return 0;
}
CVI_S32 CVI_VENC_SetJpegParam(VENC_CHN channel, const VENC_JPEG_PARAM_S *param) {
    if (channel != 1 || param->u32Qfactor != 90 || param->u32MCUPerECS) abort();
    return 0;
}
CVI_S32 CVI_VENC_StartRecvFrame(VENC_CHN channel, const VENC_RECV_PIC_PARAM_S *param) {
    if (channel != 1 || !created || !configured || param->s32RecvPicNum != 1) abort();
    receiving = true; return 0;
}
CVI_S32 CVI_VENC_SendFrame(VENC_CHN channel, const VIDEO_FRAME_INFO_S *frame, CVI_S32 timeout) {
    if (channel != 1 || !held || !receiving || frame->stVFrame.u64PTS < 100 || timeout > 500) abort();
    return !strcmp(mode, "send-error") ? -1 : 0;
}
CVI_S32 CVI_VENC_QueryStatus(VENC_CHN channel, VENC_CHN_STATUS_S *status) {
    (void)channel;
    status->u32CurPacks = !strcmp(mode, "empty") ? 0 : 1;
    return 0;
}
CVI_S32 CVI_VENC_GetStream(VENC_CHN channel, VENC_STREAM_S *stream, CVI_S32 timeout) {
    (void)timeout;
    if (channel != 1 || !receiving || stream->u32PackCount < 1) abort();
    if (!strcmp(mode, "stream-error")) return -1;
    stream->u32PackCount = 1;
    memset(stream->pstPack, 0, sizeof(*stream->pstPack));
    stream->pstPack[0].pu8Addr = jpeg;
    stream->pstPack[0].u32Offset = !strcmp(mode, "bad-offset") ? 99 : 1;
    stream->pstPack[0].u32Len = sizeof(jpeg);
    acquired = true; return 0;
}
CVI_S32 CVI_VENC_ReleaseStream(VENC_CHN channel, VENC_STREAM_S *stream) {
    (void)channel; (void)stream;
    if (!acquired) abort();
    acquired = false; return 0;
}
CVI_S32 CVI_VENC_StopRecvFrame(VENC_CHN channel) {
    (void)channel;
    receiving = false; return 0;
}
CVI_S32 CVI_VENC_DestroyChn(VENC_CHN channel) {
    (void)channel;
    if (!created || receiving || acquired) abort();
    created = false; return !strcmp(mode, "destroy-error") ? -1 : 0;
}
#include "gc2093_snapshot.h"
static void stop_server(int number) { (void)number; stopping = 1; }
int main(int argc, char **argv) {
    unsigned char *image = NULL;
    size_t size = 0;
    CVI_U64 pts = 0;
    const char *error = NULL;
    int result;
    if (argc != 2) return 2;
    mode = argv[1];
    if (!strcmp(mode, "socket")) {
        signal(SIGTERM, stop_server);
        if (gc2093_snapshot_start()) return 2;
        puts("ready"); fflush(stdout);
        while (!stopping) pause();
        return gc2093_snapshot_stop() ? 2 : 0;
    }
    result = gc2093_snapshot_capture(&image, &size, &pts, &error);
    if (held || created || receiving || acquired || frame_gets != frame_releases) return 2;
    if (!result && (pts < 100 || size != sizeof(jpeg)-1 || memcmp(image, jpeg+1, size))) return 2;
    free(image);
    return result ? 1 : 0;
}
'''
with tempfile.TemporaryDirectory(prefix="gc2093-snapshot-") as directory:
    root = Path(directory)
    source, binary, endpoint = root / "snapshot.c", root / "snapshot", root / "photo.sock"
    source.write_text(harness)
    subprocess.run([
        "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-pthread",
        "-I" + str(sdk / "middleware/v2/include"),
        "-I" + str(sdk / "middleware/v2/sample/sensor_test"),
        "-I" + str(sdk / "osdrv/interdrv/v2/include/common/uapi"),
        "-I" + str(sdk / "osdrv/interdrv/v2/include/chip/mars/uapi"),
        '-DGC2093_SNAPSHOT_PATH="' + str(endpoint) + '"',
        str(source), "-o", str(binary),
    ], check=True)
    subprocess.run([str(binary), "success"], check=True)
    for mode in ("stale", "dimensions", "module-error", "create-error", "send-error",
                 "empty", "stream-error", "bad-offset", "destroy-error"):
        assert subprocess.run([str(binary), mode]).returncode == 1, mode
    process = subprocess.Popen([str(binary), "socket"], stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "ready"
        assert stat.S_IMODE(endpoint.stat().st_mode) == 0o700
        assert subprocess.run([str(binary), "socket"]).returncode == 2
        for _ in range(2):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.connect(str(endpoint))
                with client.makefile("rb") as stream:
                    magic, size, pts = struct.unpack("<4sIQ", stream.read(16))
                    assert magic == b"GCJP" and pts >= 100
                    assert stream.read(size) == b"\xff\xd8jpeg\xff\xd9"
    finally:
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=3) == 0
    assert not endpoint.exists()
print("PASS: fresh VPSS snapshots, JPEG initialization/pack offsets, error cleanup and root-only IPC")

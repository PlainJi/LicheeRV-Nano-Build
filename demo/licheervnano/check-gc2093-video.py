#!/usr/bin/env python3
import subprocess
import tempfile
import os
import signal
import socket
import stat
import struct
from pathlib import Path


sdk = Path(__file__).resolve().parents[2]
source = (sdk / "middleware/v2/sample/sensor_test/sensor_test.c").read_text()
start = source.index("static int gc2093_sdk_check(")
record_code = source[start:source.index("static int gc2093_raw_capture(", start)]
harness = r'''
#include <errno.h>
#include <inttypes.h>
#include <stdbool.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <stddef.h>
#include <time.h>
#include <unistd.h>
#include "cvi_venc.h"
#include "cvi_sys.h"
#include "cvi_vpss.h"
#include "cvi_vb.h"
#include "cvi_isp.h"
#include "cvi_ae.h"

static volatile sig_atomic_t gc2093_photo_stop;
static bool gc2093_isp_debug;
static bool gc2093_service_mode;
static int gc2093_service_fd = -1;
static const char *gc2093_isp_profile;
static ISP_EXPOSURE_ATTR_S gc2093_original_exposure, test_exposure;
static ISP_SHARPEN_ATTR_S gc2093_original_sharpen, test_sharpen;
static ISP_PRESHARPEN_ATTR_S gc2093_original_presharpen, test_presharpen;
static ISP_YNR_ATTR_S gc2093_original_ynr, test_ynr;
static bool gc2093_exposure_changed, gc2093_sharpen_changed, gc2093_ynr_changed;
static bool gc2093_vpss_ready;
static int g_stViConfig, cleanup_step;
static const char *mode;
static unsigned int frames, releases;
static bool bound, receiving, created;
static int64_t elapsed;
static unsigned char payload[] = {0xaa, 0xbb, 0, 0, 0, 1, 0x65};
static void gc2093_diagnostics(void) {}
CVI_S32 CVI_ISP_QueryExposureInfo(VI_PIPE pipe, ISP_EXP_INFO_S *info) {
    (void)pipe;
    if (strcmp(mode, "diagnostic-error") == 0) return -1;
    memset(info, 0, sizeof(*info));
    info->u32ExpTime = 33000;
    info->u32ISO = 100;
    info->u32AGain = info->u32DGain = info->u32ISPDGain = 1024;
    info->u32Fps = 3000;
    return 0;
}
CVI_S32 CVI_ISP_GetExposureAttr(VI_PIPE pipe, ISP_EXPOSURE_ATTR_S *attr) {
    (void)pipe; *attr = test_exposure; return 0;
}
CVI_S32 CVI_ISP_SetExposureAttr(VI_PIPE pipe, const ISP_EXPOSURE_ATTR_S *attr) {
    (void)pipe; test_exposure = *attr;
    if (strcmp(mode, "control-rollback-error") == 0) return -1;
    return strcmp(mode, "profile-error") == 0 && attr->enOpType == OP_TYPE_MANUAL ? -1 : 0;
}
CVI_S32 CVI_ISP_GetSharpenAttr(VI_PIPE pipe, ISP_SHARPEN_ATTR_S *attr) {
    (void)pipe; *attr = test_sharpen; return 0;
}
CVI_S32 CVI_ISP_SetSharpenAttr(VI_PIPE pipe, const ISP_SHARPEN_ATTR_S *attr) {
    (void)pipe; test_sharpen = *attr; return 0;
}
CVI_S32 CVI_ISP_GetPreSharpenAttr(VI_PIPE pipe, ISP_PRESHARPEN_ATTR_S *attr) {
    (void)pipe; *attr = test_presharpen; return 0;
}
CVI_S32 CVI_ISP_SetPreSharpenAttr(VI_PIPE pipe, const ISP_PRESHARPEN_ATTR_S *attr) {
    (void)pipe; test_presharpen = *attr;
    return strcmp(mode, "profile-sharpen-error") == 0 && !attr->Enable ? -1 : 0;
}
CVI_S32 CVI_ISP_GetNRAttr(VI_PIPE pipe, ISP_NR_ATTR_S *attr) {
    (void)pipe; memset(attr, 0, sizeof(*attr)); return 0;
}
CVI_S32 CVI_ISP_GetTNRAttr(VI_PIPE pipe, ISP_TNR_ATTR_S *attr) {
    (void)pipe; memset(attr, 0, sizeof(*attr)); return 0;
}
CVI_S32 CVI_ISP_GetYNRAttr(VI_PIPE pipe, ISP_YNR_ATTR_S *attr) {
    (void)pipe; *attr = test_ynr; return 0;
}
CVI_S32 CVI_ISP_SetYNRAttr(VI_PIPE pipe, const ISP_YNR_ATTR_S *attr) {
    (void)pipe; test_ynr = *attr; return 0;
}
CVI_S32 CVI_ISP_GetCNRAttr(VI_PIPE pipe, ISP_CNR_ATTR_S *attr) {
    (void)pipe; memset(attr, 0, sizeof(*attr)); return 0;
}
static int next_cleanup(int step) {
    if (++cleanup_step != step) abort();
    return 0;
}
static int SAMPLE_COMM_VI_DestroyIsp(int *config) {
    (void)config; return next_cleanup(1);
}
CVI_S32 CVI_VI_DisableChn(VI_PIPE pipe, VI_CHN channel) {
    (void)pipe; (void)channel; next_cleanup(2);
    return strcmp(mode, "cleanup-error") == 0 ? -1 : 0;
}
CVI_S32 CVI_VPSS_DisableChn(VPSS_GRP group, VPSS_CHN channel) {
    (void)group; (void)channel; return next_cleanup(3);
}
CVI_S32 CVI_VPSS_StopGrp(VPSS_GRP group) {
    (void)group; return next_cleanup(4);
}
CVI_S32 CVI_VPSS_DestroyGrp(VPSS_GRP group) {
    (void)group; return next_cleanup(5);
}
static int SAMPLE_COMM_VI_DestroyVi(int *config) {
    (void)config; return next_cleanup(6);
}
CVI_S32 CVI_SYS_Exit(void) { return next_cleanup(7); }
CVI_S32 CVI_VB_Exit(void) { return next_cleanup(8); }
static int test_clock_gettime(clockid_t clock, struct timespec *now) {
    (void)clock;
    now->tv_sec = elapsed / 1000000;
    now->tv_nsec = (elapsed % 1000000) * 1000;
    return 0;
}
static int test_select(int nfds, fd_set *readfds, fd_set *writefds,
                       fd_set *exceptfds, struct timeval *timeout) {
    (void)nfds; (void)readfds; (void)writefds; (void)exceptfds; (void)timeout;
    return strcmp(mode, "timeout") == 0 || strcmp(mode, "control-timeout") == 0 ? 0 : 1;
}
static size_t test_fwrite(const void *data, size_t size, size_t count, FILE *output) {
    if (strcmp(mode, "write-error") == 0) {
        errno = ENOSPC;
        return 0;
    }
    return fwrite(data, size, count, output);
}
CVI_S32 CVI_VENC_CreateChn(VENC_CHN channel, const VENC_CHN_ATTR_S *attr) {
    (void)channel; (void)attr; created = true; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_GetH264Vui(VENC_CHN channel, VENC_H264_VUI_S *vui) {
    (void)channel; memset(vui, 0, sizeof(*vui)); return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_SetH264Vui(VENC_CHN channel, const VENC_H264_VUI_S *vui) {
    (void)channel; (void)vui; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_GetFd(VENC_CHN channel) {
    (void)channel; return 10;
}
CVI_S32 SAMPLE_COMM_VPSS_Bind_VENC(VPSS_GRP group, VPSS_CHN channel, VENC_CHN encoder) {
    (void)group; (void)channel; (void)encoder; bound = true; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_StartRecvFrame(VENC_CHN channel, const VENC_RECV_PIC_PARAM_S *receive) {
    (void)channel; (void)receive;
    if (!bound || strcmp(mode, "start-error") == 0) return -1;
    receiving = true; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_QueryStatus(VENC_CHN channel, VENC_CHN_STATUS_S *status) {
    (void)channel;
    status->u32CurPacks = strcmp(mode, "empty") == 0 ? 0 : 2;
    return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_GetStream(VENC_CHN channel, VENC_STREAM_S *stream, CVI_S32 timeout) {
    (void)channel; (void)timeout;
    if (!receiving || stream->u32PackCount < 2) return -1;
    elapsed += 33333;
    memset(stream->pstPack, 0, 2 * sizeof(*stream->pstPack));
    stream->u32PackCount = 2;
    for (unsigned int i = 0; i < 2; i++) {
        stream->pstPack[i].pu8Addr = payload;
        stream->pstPack[i].u32Len = sizeof(payload);
        stream->pstPack[i].u32Offset = strcmp(mode, "bad-offset") == 0 ? 99 : 2;
        stream->pstPack[i].u64PTS = strcmp(mode, "bad-pts") == 0 ? 1 : elapsed;
    }
    frames++;
    if (strcmp(mode, "interrupt") == 0 && frames == 3) gc2093_photo_stop = 1;
    return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_ReleaseStream(VENC_CHN channel, VENC_STREAM_S *stream) {
    (void)channel; (void)stream; releases++; return CVI_SUCCESS;
}
CVI_S32 SAMPLE_COMM_VPSS_UnBind_VENC(VPSS_GRP group, VPSS_CHN channel, VENC_CHN encoder) {
    (void)group; (void)channel; (void)encoder; bound = false; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_StopRecvFrame(VENC_CHN channel) {
    (void)channel; receiving = false; return CVI_SUCCESS;
}
CVI_S32 CVI_VENC_DestroyChn(VENC_CHN channel) {
    (void)channel; created = false;
    return strcmp(mode, "destroy-error") == 0 ? -1 : CVI_SUCCESS;
}
#define clock_gettime test_clock_gettime
#define select test_select
#define fwrite test_fwrite
'''
harness += '''
#define GC2093_SNAPSHOT_H
static int gc2093_snapshot_start(void) { return 0; }
static int gc2093_snapshot_stop(void) { return 0; }
'''
harness += record_code
harness += r'''
static void stop_control(int number) {
    (void)number;
    gc2093_photo_stop = 1;
}
static int command(const char *text, const char *prefix) {
    char input[256], reply[1024];
    snprintf(input, sizeof(input), "%s", text);
    int result = gc2093_control_command(input, reply, sizeof(reply));
    if (strncmp(reply, prefix, strlen(prefix))) {
        fprintf(stderr, "Unexpected reply for %s: %s\n", text, reply);
        abort();
    }
    return result;
}
int main(int argc, char **argv) {
    int result;
    if (argc > 1 && strcmp(argv[1], "--client") == 0)
        return gc2093_control_client(argc - 2, argv + 2);
    if (argc != 3) return 2;
    camera_control_profile(0);
    mode = argv[2];
    test_exposure.enOpType = OP_TYPE_AUTO;
    test_exposure.stAuto.stExpTimeRange.u32Min = 10;
    test_exposure.stAuto.stExpTimeRange.u32Max = 100000;
    test_sharpen.Enable = test_presharpen.Enable = CVI_TRUE;
    test_sharpen.stManual.OverShootGain = 3;
    test_presharpen.stManual.UnderShootGain = 5;
    test_ynr.FiltMode = 17;
    if (strcmp(mode, "control-unit") == 0 || strcmp(mode, "control-server") == 0) {
        int fd = gc2093_control_start();
        if (fd < 0) return 2;
        if (strcmp(mode, "control-server") == 0) {
            signal(SIGTERM, stop_control);
            while (!gc2093_photo_stop) {
                if (gc2093_control_poll(fd) != 0) return 2;
                usleep(1000);
            }
        } else {
            if (command("manual 12000 4096 2048 2048", "OK ") ||
                test_exposure.enOpType != OP_TYPE_MANUAL ||
                test_exposure.stManual.u32ExpTime != 12000 ||
                test_exposure.stManual.u32AGain != 4096 ||
                test_exposure.stManual.u32DGain != 2048 ||
                test_exposure.stManual.u32ISPDGain != 2048 ||
                test_exposure.stManual.enGainType != AE_TYPE_GAIN ||
                test_exposure.stManual.enExpTimeOpType != OP_TYPE_MANUAL ||
                test_exposure.stManual.enAGainOpType != OP_TYPE_MANUAL ||
                test_exposure.stManual.enDGainOpType != OP_TYPE_MANUAL ||
                test_exposure.stManual.enISPDGainOpType != OP_TYPE_MANUAL) return 2;
            const char *invalid[] = {"", "stop", "auto x", "manual 33001 1024 1024 1024",
                "manual 0 1024 1024 1024", "manual 8000 74977 1024 1024",
                "manual 8000 1024 10241 1024", "manual 8000 1024 1024 32768",
                "manual 8000 1023 1024 1024", "manual -10 1024 1024 1024",
                "manual 1e4 1024 1024 1024", "manual 8000 1024 1024 1024 extra",
                "sharpen 256", "ynr -1", "presharpen 999999999999999999999999"};
            ISP_EXPOSURE_ATTR_S before = test_exposure;
            for (size_t i = 0; i < sizeof(invalid)/sizeof(invalid[0]); i++) {
                if (command(invalid[i], "ERR ") || memcmp(&before, &test_exposure, sizeof(before)))
                    return 2;
            }
            camera_control_profile(1);
            if (command("manual 8000 68200 16373 1024", "OK ") ||
                command("manual 8000 68201 1024 1024", "ERR ") ||
                command("manual 8000 1024 16374 1024", "ERR ") ||
                command("reset", "OK ")) return 2;
            camera_control_profile(0);
            if (command("auto", "OK ") || test_exposure.enOpType != OP_TYPE_AUTO ||
                test_exposure.stAuto.enAEMode != AE_MODE_FIX_FRAME_RATE ||
                test_exposure.stAuto.stExpTimeRange.u32Max != 33000) return 2;
            if (command("sharpen 0", "OK ") || test_sharpen.Enable ||
                command("presharpen 12", "OK ") || !test_presharpen.Enable ||
                test_presharpen.stManual.GlobalGain != 12 ||
                command("ynr 24", "OK ") || !test_ynr.Enable ||
                test_ynr.stManual.NoiseSuppressStr != 24 ||
                test_sharpen.stManual.OverShootGain != 3 ||
                test_presharpen.stManual.UnderShootGain != 5 ||
                test_ynr.FiltMode != 17) return 2;
            for (int i = 0; i < ISP_AUTO_ISO_STRENGTH_NUM; i++)
                if (test_sharpen.stAuto.GlobalGain[i] != 0 ||
                    test_presharpen.stAuto.GlobalGain[i] != 12 ||
                    test_ynr.stAuto.NoiseSuppressStr[i] != 24) return 2;
            if (command("status", "OK mode=auto") || command("reset", "OK ") ||
                memcmp(&test_exposure, &gc2093_original_exposure, sizeof(test_exposure)) ||
                memcmp(&test_sharpen, &gc2093_original_sharpen, sizeof(test_sharpen)) ||
                memcmp(&test_presharpen, &gc2093_original_presharpen, sizeof(test_presharpen)) ||
                memcmp(&test_ynr, &gc2093_original_ynr, sizeof(test_ynr))) return 2;
            mode = "profile-error";
            if (command("manual 8000 1024 1024 1024", "ERR ") ||
                memcmp(&test_exposure, &gc2093_original_exposure, sizeof(test_exposure))) return 2;
            mode = "diagnostic-error";
            if (command("status", "ERR ")) return 2;
            mode = "control-rollback-error";
            if (command("manual 8000 1024 1024 1024", "ERR ") != -1) return 2;
            mode = "control-unit";
            if (command("sharpen 10", "OK ") || command("ynr 32", "OK ")) return 2;
        }
        if (gc2093_control_stop(fd) || gc2093_isp_profile_restore() ||
            memcmp(&test_sharpen, &gc2093_original_sharpen, sizeof(test_sharpen)) ||
            memcmp(&test_ynr, &gc2093_original_ynr, sizeof(test_ynr)) ||
            gc2093_exposure_changed || gc2093_sharpen_changed || gc2093_ynr_changed) return 2;
        return 0;
    }
    if (strncmp(mode, "profile-", 8) == 0) {
        ISP_EXPOSURE_ATTR_S original_exposure = test_exposure;
        ISP_SHARPEN_ATTR_S original_sharpen = test_sharpen;
        ISP_PRESHARPEN_ATTR_S original_presharpen = test_presharpen;
        bool no_sharpen = strcmp(mode, "profile-no-sharpen") == 0 ||
                          strcmp(mode, "profile-sharpen-error") == 0;
        gc2093_isp_profile = no_sharpen ? "no-sharpen" : "low-gain";
        result = gc2093_isp_profile_apply();
        if (no_sharpen) {
            if (test_sharpen.Enable || test_presharpen.Enable) return 2;
        } else if (test_exposure.enOpType != OP_TYPE_MANUAL ||
                   test_exposure.stManual.u32ExpTime > 33333 ||
                   test_exposure.stManual.u32AGain != 4096 ||
                   test_exposure.stManual.u32DGain != 1024 ||
                   test_exposure.stManual.u32ISPDGain != 1024) return 2;
        if (gc2093_isp_profile_restore() != 0 ||
            memcmp(&original_exposure, &test_exposure, sizeof(test_exposure)) ||
            memcmp(&original_sharpen, &test_sharpen, sizeof(test_sharpen)) ||
            memcmp(&original_presharpen, &test_presharpen, sizeof(test_presharpen)) ||
            gc2093_exposure_changed || gc2093_sharpen_changed) return 2;
        return result == 0 ? 0 : 1;
    }
    gc2093_isp_debug = strncmp(mode, "diagnostic", 10) == 0;
    if (strcmp(mode, "control-record") == 0 || strcmp(mode, "control-timeout") == 0)
        gc2093_isp_profile = "control";
    if (strcmp(mode, "service") == 0) {
        FILE *file = fopen(argv[1], "wx");
        if (!file) return 2;
        gc2093_service_fd = dup(fileno(file));
        fclose(file);
        gc2093_service_mode = true;
    }
    if (strncmp(mode, "cleanup", 7) == 0) {
        gc2093_vpss_ready = true;
        result = gc2093_camera_stop();
        if (cleanup_step != 8 || gc2093_vpss_ready) return 2;
        return result == 0 ? 0 : 1;
    }
    result = gc2093_record(argv[1], 1);
    if (gc2093_isp_profile && gc2093_isp_profile_restore() != 0) return 2;
    if (created || receiving || bound || frames != releases) return 2;
    return result == 0 ? 0 : 1;
}
'''
with tempfile.TemporaryDirectory(prefix="gc2093-video-check-") as directory:
    temporary = Path(directory)
    harness_source = temporary / "record_test.c"
    executable = temporary / "record_test"
    harness_source.write_text(harness)
    subprocess.run([
        "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
        "-I" + str(sdk / "middleware/v2/include"),
        "-I" + str(sdk / "middleware/v2/sample/sensor_test"),
        '-DGC2093_CONTROL_PATH="' + str(temporary / "control.sock") + '"',
        "-I" + str(sdk / "middleware/v2/include/isp/sg200x"),
        "-I" + str(sdk / "osdrv/interdrv/v2/include/common/uapi"),
        "-I" + str(sdk / "osdrv/interdrv/v2/include/chip/mars/uapi"),
        str(harness_source), "-o", str(executable),
    ], check=True)
    subprocess.run([str(executable), "unused", "control-unit"], check=True)
    server = subprocess.Popen([str(executable), "unused", "control-server"],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert "Live ISP control ready:" in server.stdout.readline()
        endpoint = temporary / "control.sock"
        assert stat.S_IMODE(endpoint.stat().st_mode) == 0o700
        # A second listener must not remove or take over the active socket.
        assert subprocess.run([str(executable), "unused", "control-server"]).returncode == 2
        def client(*args, expected=0):
            completed = subprocess.run([str(executable), "--client", *args],
                                       capture_output=True, text=True, timeout=5)
            assert completed.returncode == expected, completed.stdout + completed.stderr
            return completed.stdout
        assert "OK mode=auto" in client("status")
        client("manual", "10000", "4096", "1024", "1024")
        assert "requested_manual: exposure_us=10000 again=4096" in client("status")
        client("sharpen", "0")
        client("ynr", "20")
        client("manual", "999999", "1024", "1024", "1024", expected=1)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as raw:
            raw.bind("\0gc2093-test-" + str(os.getpid()))
            raw.settimeout(2)
            for packet in (b"x" * 300, b"status\0ignored"):
                raw.sendto(packet, str(endpoint))
                assert raw.recv(1024).startswith(b"ERR ")
        client("reset")
        client("auto")
    finally:
        server.send_signal(signal.SIGTERM)
        server.communicate(timeout=5)
    assert server.returncode == 0
    assert not endpoint.exists(), "Control socket was not removed"
    client("status", expected=1)
    recorded = temporary / "success.h264"
    subprocess.run([str(executable), str(recorded), "success"], check=True)
    expected_frame = b"\0\0\0\1\x65" * 2
    original = recorded.read_bytes()
    assert original == expected_frame * 32, "Packet offsets/count or duration incorrect"
    service = temporary / "service.bin"
    subprocess.run([str(executable), str(service), "service"], check=True)
    packets = service.read_bytes()
    for index in range(32):
        begin = index * (16 + len(expected_frame))
        magic, size, pts = struct.unpack_from("<4sIQ", packets, begin)
        assert magic == b"GC29" and size == len(expected_frame)
        assert packets[begin + 16:begin + 16 + size] == expected_frame
    assert len(packets) == 32 * (16 + len(expected_frame))
    controlled = temporary / "controlled.h264"
    subprocess.run([str(executable), str(controlled), "control-record"], check=True)
    assert controlled.read_bytes() == original
    assert not endpoint.exists(), "Successful recording left a control socket"
    assert subprocess.run([str(executable), str(recorded), "success"]).returncode == 1
    assert recorded.read_bytes() == original, "Existing recording was overwritten"
    interrupted = temporary / "interrupted.h264"
    subprocess.run([str(executable), str(interrupted), "interrupt"], check=True)
    assert interrupted.read_bytes() == expected_frame * 3
    diagnostic = temporary / "diagnostic.h264"
    subprocess.run([str(executable), str(diagnostic), "diagnostic"], check=True)
    assert diagnostic.read_bytes() == original, "Read-only diagnostics changed recording"
    for mode, expected in (("profile-no-sharpen", 0), ("profile-low-gain", 0),
                           ("profile-error", 1), ("profile-sharpen-error", 1)):
        assert subprocess.run([str(executable), str(temporary / "unused"), mode]).returncode == expected
    for mode, expected in (("cleanup", 0), ("cleanup-error", 1)):
        assert subprocess.run([str(executable), str(temporary / "unused"), mode]).returncode == expected
    for mode in ("timeout", "empty", "bad-offset", "bad-pts", "write-error", "start-error", "destroy-error",
                 "diagnostic-error", "control-timeout"):
        failed = temporary / (mode + ".h264")
        assert subprocess.run([str(executable), str(failed), mode]).returncode == 1, mode
        assert not failed.exists(), "Failed recording was left behind: " + mode
        assert not endpoint.exists(), "Failed recording left a control socket"
print("PASS: bound-input startup order, packet offsets, timed recording, no overwrite, "
      "signal finalization, ISP diagnostics/profile restoration, stream/write/SDK failures, "
      "live ISP commands/socket acknowledgements/validation/rollback/reset, "
      "VI DMA teardown order and resource cleanup")
print("Mocked encoder only; real frame rate and playable H.264 require board verification.")

#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <math.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include "auo620-display.h"
#include "cvi_vdec.h"
#include "cvi_vb.h"
#include "cvi_vpss.h"
#include "cvi_sys.h"
#include "lvgl-demo/lv_port_tick.h"

static volatile sig_atomic_t stopping;
static atomic_bool failed;
static VB_POOL video_pool = VB_INVALID_POOLID;
static bool group_ready, vpss_channel_ready, group_started, pool_attached;

static void stop_handler(int signal_number)
{
    (void)signal_number;
    stopping = 1;
}

static int sdk(int result, const char *operation)
{
    if (result != CVI_SUCCESS) {
        fprintf(stderr, "%s failed: 0x%x\n", operation, (unsigned int)result);
        atomic_store(&failed, true);
        return -1;
    }
    return 0;
}

#define SDK(call) sdk((call), #call)

static int video_vpss_mode(void)
{
    VPSS_MODE_S mode;
    if (SDK(CVI_SYS_GetVPSSModeEx(&mode)))
        return -1;
    if (mode.enMode == VPSS_MODE_DUAL &&
        mode.aenInput[0] == VPSS_INPUT_ISP && mode.aenInput[1] == VPSS_INPUT_MEM)
        return 0;
    for (int group = 0; group < VPSS_MAX_GRP_NUM; group++) {
        VPSS_GRP_ATTR_S attr;
        int result = CVI_VPSS_GetGrpAttr(group, &attr);
        if (result == CVI_SUCCESS) {
            fprintf(stderr, "Cannot change VPSS mode while group %d exists\n", group);
            atomic_store(&failed, true);
            return -1;
        }
        if (result != CVI_ERR_VPSS_UNEXIST)
            return SDK(result);
    }
    mode = (VPSS_MODE_S) {
        .enMode = VPSS_MODE_DUAL, .aenInput = {VPSS_INPUT_ISP, VPSS_INPUT_MEM}
    };
    if (SDK(CVI_SYS_SetVPSSModeEx(&mode)) || SDK(CVI_SYS_GetVPSSModeEx(&mode)))
        return -1;
    if (mode.enMode != VPSS_MODE_DUAL ||
        mode.aenInput[0] != VPSS_INPUT_ISP || mode.aenInput[1] != VPSS_INPUT_MEM) {
        fprintf(stderr, "VPSS did not accept the ISP/MEM dual mode\n");
        atomic_store(&failed, true);
        return -1;
    }
    return 0;
}

static int video_output_start(void)
{
    if (video_vpss_mode())
        return -1;
    /* Group 0 / device 0 belongs to the camera's online ISP path. */
    VPSS_GRP_ATTR_S group = {
        .u32MaxW = 720, .u32MaxH = 1280, .enPixelFormat = PIXEL_FORMAT_YUV_PLANAR_420,
        .stFrameRate = {-1, -1}, .u8VpssDev = 1
    };
    if (SDK(CVI_VPSS_CreateGrp(1, &group)))
        return -1;
    group_ready = true;
    VPSS_CHN_ATTR_S channel = {
        .u32Width = 720, .u32Height = 1280, .enVideoFormat = VIDEO_FORMAT_LINEAR,
        .enPixelFormat = PIXEL_FORMAT_RGB_888_PLANAR,
        .stFrameRate = {-1, -1}, .u32Depth = 1,
        .stAspectRatio = {.enMode = ASPECT_RATIO_NONE}
    };
    if (SDK(CVI_VPSS_SetChnAttr(1, 0, &channel)))
        return -1;
    VB_POOL_CONFIG_S config = {
        .u32BlkSize = 768 * 1280 * 3, .u32BlkCnt = 4,
        .enRemapMode = VB_REMAP_MODE_NONE, .acName = "video-display"
    };
    video_pool = CVI_VB_CreatePool(&config);
    if (video_pool == VB_INVALID_POOLID) {
        fprintf(stderr, "Cannot create private video output pool\n");
        atomic_store(&failed, true);
        return -1;
    }
    if (SDK(CVI_VPSS_AttachVbPool(1, 0, video_pool)))
        return -1;
    pool_attached = true;
    if (SDK(CVI_VPSS_EnableChn(1, 0)))
        return -1;
    vpss_channel_ready = true;
    if (SDK(CVI_VPSS_StartGrp(1)))
        return -1;
    group_started = true;
    return 0;
}

static int video_output_frame(VIDEO_FRAME_INFO_S *decoded)
{
    /* MIPI expects RGB; VPSS converts external decoder buffers into VO-safe RGB planes. */
    if (SDK(CVI_VPSS_SendFrame(1, decoded, 1000)))
        return -1;
    VIDEO_FRAME_INFO_S output;
    if (SDK(CVI_VPSS_GetChnFrame(1, 0, &output, 1000)))
        return -1;
    int result = auo620_display_frame(&output);
    if (SDK(CVI_VPSS_ReleaseChnFrame(1, 0, &output)))
        result = -1;
    return result;
}

static void video_output_stop(void)
{
    if (group_started)
        SDK(CVI_VPSS_StopGrp(1));
    if (vpss_channel_ready)
        SDK(CVI_VPSS_DisableChn(1, 0));
    if (pool_attached)
        SDK(CVI_VPSS_DetachVbPool(1, 0));
    if (group_ready)
        SDK(CVI_VPSS_DestroyGrp(1));
    if (video_pool != VB_INVALID_POOLID)
        SDK(CVI_VB_DestroyPool(video_pool));
}

static int read_exact(void *buffer, size_t length)
{
    size_t offset = 0;
    while (offset < length && !stopping && !atomic_load(&failed)) {
        struct pollfd input = {.fd = STDIN_FILENO, .events = POLLIN};
        int result = poll(&input, 1, 200);
        if (result < 0) {
            if (errno == EINTR)
                continue;
            perror("video input poll");
            return -1;
        }
        if (!result)
            continue;
        ssize_t count = read(STDIN_FILENO, (uint8_t *)buffer + offset, length - offset);
        if (count < 0 && errno == EINTR)
            continue;
        if (count <= 0) {
            if (count < 0)
                perror("video input read");
            else
                fprintf(stderr, "Video input ended unexpectedly\n");
            return -1;
        }
        offset += (size_t)count;
    }
    return offset == length ? 0 : -1;
}

static void *send_packets(void *unused)
{
    (void)unused;
    const size_t capacity = 4 * 1024 * 1024;
    uint8_t *packet = malloc(capacity);
    if (!packet) {
        perror("video packet allocation");
        atomic_store(&failed, true);
        return NULL;
    }
    while (!stopping && !atomic_load(&failed)) {
        uint8_t header[4];
        if (read_exact(header, sizeof(header)))
            break;
        uint32_t length = (uint32_t)header[0] | ((uint32_t)header[1] << 8) |
                          ((uint32_t)header[2] << 16) | ((uint32_t)header[3] << 24);
        if (!length || length > capacity) {
            fprintf(stderr, "Invalid video packet length: %u\n", length);
            atomic_store(&failed, true);
            break;
        }
        if (read_exact(packet, length))
            break;
        VDEC_STREAM_S stream = {
            .u32Len = length, .pu8Addr = packet, .bEndOfFrame = CVI_TRUE,
            .bDisplay = CVI_TRUE
        };
        int result;
        do {
            result = CVI_VDEC_SendStream(0, &stream, 1000);
            if (result == CVI_ERR_VDEC_BUF_FULL && !stopping && !atomic_load(&failed)) {
                struct timespec pause = {.tv_nsec = 5000000};
                nanosleep(&pause, NULL);
            }
        } while (result == CVI_ERR_VDEC_BUF_FULL && !stopping && !atomic_load(&failed));
        if (stopping || atomic_load(&failed))
            break;
        if (SDK(result))
            break;
    }
    if (!stopping)
        atomic_store(&failed, true);
    free(packet);
    return NULL;
}

int main(int argc, char **argv)
{
    char *end = NULL;
    double fps = argc == 2 ? strtod(argv[1], &end) : 0;
    if (argc != 2 || !end || *end || !isfinite(fps) || fps < 1 || fps > 60) {
        fprintf(stderr, "Usage: auo620-video FPS (1..60); framed H264 on stdin\n");
        return 1;
    }
    struct sigaction action = {.sa_handler = stop_handler};
    sigemptyset(&action.sa_mask);
    sigaction(SIGTERM, &action, NULL);
    sigaction(SIGINT, &action, NULL);
    if (auo620_display_start(PIXEL_FORMAT_RGB_888_PLANAR)) {
        auo620_display_stop();
        return 1;
    }
    /* SYS_Init opens VI too; holding that unused fd prevents camera restart cleanup. */
    if (SDK(CVI_SYS_VI_Close())) {
        auo620_display_stop();
        return 1;
    }
    bool decoder_ready = false, receiving = false, thread_ready = false;
    pthread_t sender;
    VDEC_CHN_ATTR_S attr = {
        .enType = PT_H264, .enMode = VIDEO_MODE_FRAME,
        .u32PicWidth = 720, .u32PicHeight = 1280,
        .u32StreamBufSize = 2 * 1024 * 1024, .u32FrameBufCnt = 8,
        .stVdecVideoAttr = {.u32RefFrameNum = 4}
    };
    if (video_output_start())
        goto cleanup;
    if (SDK(CVI_VDEC_CreateChn(0, &attr)))
        goto cleanup;
    decoder_ready = true;
    if (SDK(CVI_VDEC_StartRecvStream(0)))
        goto cleanup;
    receiving = true;
    int error = pthread_create(&sender, NULL, send_packets, NULL);
    if (error) {
        errno = error;
        perror("video sender thread");
        atomic_store(&failed, true);
        goto cleanup;
    }
    thread_ready = true;
    uint64_t frames = 0, start = 0, last_frame = lv_port_tick_ms();
    while (!stopping && !atomic_load(&failed)) {
        VIDEO_FRAME_INFO_S frame;
        int result = CVI_VDEC_GetFrame(0, &frame, 100);
        /* This SDK reports INVALID_RET while no decoded picture is available. */
        if (result == CVI_ERR_VDEC_ERR_INVALID_RET || result == CVI_ERR_VDEC_BUF_EMPTY) {
            if (lv_port_tick_ms() - last_frame > 5000) {
                fprintf(stderr, "Hardware decoder produced no frame for 5 seconds\n");
                atomic_store(&failed, true);
                break;
            }
            struct timespec pause = {.tv_nsec = 5000000};
            nanosleep(&pause, NULL);
            continue;
        }
        if (SDK(result))
            break;
        if (!frames)
            start = lv_port_tick_ms();
        uint64_t target_ns = start * 1000000 + (uint64_t)(frames * 1000000000.0 / fps);
        struct timespec target = {
            .tv_sec = (time_t)(target_ns / 1000000000),
            .tv_nsec = (long)(target_ns % 1000000000)
        };
        while (!stopping && (error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME,
                                                    &target, NULL)) == EINTR) {}
        if (error && error != EINTR) {
            errno = error;
            perror("video pacing");
            atomic_store(&failed, true);
        }
        if (!stopping && !atomic_load(&failed)) {
            frame.stVFrame.u64PTS = target_ns / 1000;
            if (video_output_frame(&frame))
                atomic_store(&failed, true);
            else {
                frames++;
                last_frame = lv_port_tick_ms();
                if (frames == 1) {
                    printf("AUO620 video ready: hardware H264, 720x1280, %.3f FPS, muted\n", fps);
                    fflush(stdout);
                } else if (frames % 120 == 0) {
                    printf("Video frames: %llu; elapsed: %llu ms\n",
                           (unsigned long long)frames,
                           (unsigned long long)(last_frame - start));
                    fflush(stdout);
                }
            }
        }
        if (SDK(CVI_VDEC_ReleaseFrame(0, &frame)))
            break;
    }
    printf("Video stopped; displayed frames: %llu\n", (unsigned long long)frames);
cleanup:
    stopping = 1;
    if (thread_ready && (error = pthread_join(sender, NULL))) {
        errno = error;
        perror("video sender join");
        atomic_store(&failed, true);
    }
    /* Stop scanout before releasing the decoder's frame buffers. */
    if (auo620_display_blank())
        atomic_store(&failed, true);
    video_output_stop();
    if (receiving)
        SDK(CVI_VDEC_StopRecvStream(0));
    if (decoder_ready)
        SDK(CVI_VDEC_DestroyChn(0));
    if (auo620_display_stop())
        atomic_store(&failed, true);
    return atomic_load(&failed) ? 1 : 0;
}

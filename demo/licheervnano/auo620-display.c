#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <time.h>
#include <unistd.h>
#include "auo620-display.h"
#include "cvi_sys.h"
#include "cvi_vb.h"
#include "mipi_tx.h"
#include "dsi_hx8394f_auo620.h"
#include "auo620_backlight.h"

enum { WIDTH = 720, HEIGHT = 1280, STRIDE = (WIDTH * 3 + 63) & ~63,
       FRAME_BYTES = STRIDE * HEIGHT };
static VB_POOL pool = VB_INVALID_POOLID;
static int panel_fd = -1, lock_fd = -1;
static bool sys_ready, vb_ready, panel_owned, vo_ready, layer_ready, channel_ready;
static bool illuminated;

static int sdk_result(int result, const char *operation)
{
    if (result != CVI_SUCCESS) {
        fprintf(stderr, "%s failed: 0x%x\n", operation, (unsigned int)result);
        return -1;
    }
    return 0;
}

#define SDK(call) sdk_result((call), #call)

static int backlight(int value)
{
    return auo620_set_backlight(value);
}

static int display_pool_start(void)
{
    VB_POOL_CONFIG_S config = {
        .u32BlkSize = FRAME_BYTES, .u32BlkCnt = 4,
        .enRemapMode = VB_REMAP_MODE_NONE, .acName = "lvgl-display"
    };
    pool = CVI_VB_CreatePool(&config);
    if (pool == VB_INVALID_POOLID) {
        fprintf(stderr, "Cannot create private LVGL display pool\n");
        return -1;
    }
    return 0;
}

int auo620_display_start(PIXEL_FORMAT_E format)
{
    lock_fd = open("/run/auo620-display.lock", O_CREAT | O_RDWR | O_CLOEXEC, 0600);
    if (lock_fd < 0 || flock(lock_fd, LOCK_EX | LOCK_NB)) {
        perror("AUO620 display lock");
        return -1;
    }
    fprintf(stderr, "AUO620: initializing SDK and VO\n");
    if (SDK(CVI_SYS_Init()))
        return -1;
    sys_ready = true;
    /* Hold a reference without replacing another application's global pools. */
    if (SDK(CVI_VB_Init()))
        return -1;
    vb_ready = true;
    if (format == PIXEL_FORMAT_RGB_888 && display_pool_start())
        return -1;
    VO_PUB_ATTR_S current;
    if (SDK(CVI_VO_GetPubAttr(0, &current)))
        return -1;
    /* SetPubAttr establishes the userspace context and rejects an active owner. */
    VO_PUB_ATTR_S attr = {
        .enIntfType = VO_INTF_MIPI, .enIntfSync = VO_OUTPUT_USER,
        .stSyncInfo = {
            .bSynm = 1, .bIop = 1, .u16FrameRate = 60,
            .u16Vact = HEIGHT, .u16Vbb = 10, .u16Vfb = 10,
            .u16Hact = WIDTH, .u16Hbb = 144, .u16Hfb = 136,
            .u16Vpw = 4, .u16Hpw = 6
        }
    };
    if (SDK(CVI_VO_SetPubAttr(0, &attr)))
        return -1;
    fprintf(stderr, "AUO620: initializing MIPI panel\n");
    panel_fd = open("/dev/mipi-tx", O_RDWR | O_CLOEXEC);
    if (panel_fd < 0) {
        perror("/dev/mipi-tx (boot display driver must be loaded)");
        return -1;
    }
    panel_owned = true;
    if (backlight(0) || SDK(mipi_tx_disable(panel_fd)) ||
        SDK(mipi_tx_cfg(panel_fd, &dev_cfg_auo620_2lane)) ||
        SDK(mipi_tx_set_hs_settle(panel_fd, &hs_timing_cfg_auo620)) ||
        backlight(0))
        return -1;
    for (size_t i = 0; i < sizeof(dsi_init_cmds_auo620) / sizeof(dsi_init_cmds_auo620[0]); i++) {
        const struct dsc_instr *instruction = &dsi_init_cmds_auo620[i];
        struct cmd_info_s command = {
            .devno = 0, .data_type = instruction->data_type,
            .cmd_size = instruction->size, .cmd = (void *)instruction->data
        };
        if (SDK(mipi_tx_send_cmd(panel_fd, &command)))
            return -1;
        struct timespec wait = { .tv_nsec = (long)instruction->delay * 1000000 };
        if (nanosleep(&wait, NULL) && errno != EINTR) {
            perror("panel delay");
            return -1;
        }
    }
    if (SDK(CVI_VO_Enable(0)))
        return -1;
    vo_ready = true;
    VO_VIDEO_LAYER_ATTR_S layer = {
        .stDispRect = {0, 0, WIDTH, HEIGHT}, .stImageSize = {WIDTH, HEIGHT},
        .u32DispFrmRt = 60, .enPixFormat = format
    };
    if (SDK(CVI_VO_SetVideoLayerAttr(0, &layer)) || SDK(CVI_VO_SetDisplayBufLen(0, 3)) ||
        SDK(CVI_VO_EnableVideoLayer(0)))
        return -1;
    layer_ready = true;
    VO_CHN_ATTR_S channel = { .stRect = {0, 0, WIDTH, HEIGHT} };
    if (SDK(CVI_VO_SetChnAttr(0, 0, &channel)) || SDK(CVI_VO_EnableChn(0, 0)))
        return -1;
    channel_ready = true;
    if (SDK(CVI_VO_ShowPattern(0, VO_PAT_OFF)) || SDK(mipi_tx_enable(panel_fd)))
        return -1;
    return 0;
}

int auo620_display_frame(VIDEO_FRAME_INFO_S *frame)
{
    if (SDK(CVI_VO_SendFrame(0, 0, frame, 1000)))
        return -1;
    if (!illuminated) {
        if (backlight(1))
            return -1;
        illuminated = true;
    }
    return 0;
}

int auo620_display_rgb(const uint8_t *pixels, uint64_t pts_us)
{
    VB_BLK block = CVI_VB_GetBlock(pool, FRAME_BYTES);
    if (block == VB_INVALID_HANDLE) {
        fprintf(stderr, "No free LVGL display buffer; stopping instead of overwriting scanout\n");
        return -1;
    }
    CVI_U64 address = CVI_VB_Handle2PhysAddr(block);
    void *mapping = CVI_SYS_Mmap(address, FRAME_BYTES);
    int result = -1;
    if (!mapping) {
        fprintf(stderr, "Cannot map LVGL display buffer\n");
    } else {
        memcpy(mapping, pixels, FRAME_BYTES);
        VIDEO_FRAME_INFO_S frame = {
            .u32PoolId = pool,
            .stVFrame = {
                .u32Width = WIDTH, .u32Height = HEIGHT,
                .enPixelFormat = PIXEL_FORMAT_RGB_888,
                .enVideoFormat = VIDEO_FORMAT_LINEAR, .enCompressMode = COMPRESS_MODE_NONE,
                .u32Stride = {STRIDE, 0, 0}, .u32Length = {FRAME_BYTES, 0, 0},
                .u64PhyAddr = {address, 0, 0}, .u64PTS = pts_us
            }
        };
        result = auo620_display_frame(&frame);
        if (SDK(CVI_SYS_Munmap(mapping, FRAME_BYTES)))
            result = -1;
    }
    /* VO holds its own reference until scanout completes. */
    if (SDK(CVI_VB_ReleaseBlock(block)))
        result = -1;
    return result;
}

int auo620_display_blank(void)
{
    int result = 0;
    if (panel_owned && backlight(0))
        result = -1;
    if (channel_ready && SDK(CVI_VO_DisableChn(0, 0)))
        result = -1;
    if (layer_ready && SDK(CVI_VO_DisableVideoLayer(0)))
        result = -1;
    if (vo_ready && SDK(CVI_VO_Disable(0)))
        result = -1;
    channel_ready = layer_ready = vo_ready = false;
    return result;
}

int auo620_display_stop(void)
{
    int result = auo620_display_blank();
    if (panel_owned) {
        CVI_U8 commands[] = {0x28, 0x10};
        for (size_t i = 0; i < sizeof(commands); i++) {
            struct cmd_info_s command = {
                .devno = 0, .data_type = 0x05, .cmd_size = 1, .cmd = &commands[i]
            };
            if (SDK(mipi_tx_send_cmd(panel_fd, &command)))
                result = -1;
            struct timespec wait = { .tv_nsec = i ? 50000000 : 20000000 };
            nanosleep(&wait, NULL);
        }
        if (SDK(mipi_tx_disable(panel_fd)))
            result = -1;
    }
    if (pool != VB_INVALID_POOLID && SDK(CVI_VB_DestroyPool(pool)))
        result = -1;
    if (sys_ready && SDK(CVI_SYS_Exit()))
        result = -1;
    if (vb_ready && SDK(CVI_VB_Exit()))
        result = -1;
    if (panel_fd >= 0)
        close(panel_fd);
    if (lock_fd >= 0)
        close(lock_fd);
    return result;
}

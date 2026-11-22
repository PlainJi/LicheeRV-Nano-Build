#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "lvgl.h"
#include "demos/benchmark/lv_demo_benchmark.h"
#include "lv_port_tick.h"

#ifndef LVGL_HEADLESS_BUILD
#include <fcntl.h>
#include <sys/file.h>
#include "cvi_sys.h"
#include "cvi_vb.h"
#include "cvi_vo.h"
#include "mipi_tx.h"
#include "dsi_hx8394f_auo620.h"
#include "auo620_backlight.h"
#endif

enum { WIDTH = 720, HEIGHT = 1280, STRIDE = (WIDTH * 3 + 63) & ~63,
       FRAME_BYTES = STRIDE * HEIGHT };
static uint8_t framebuffer[FRAME_BYTES];
static lv_color_t draw_pixels[WIDTH * 64];
static volatile sig_atomic_t stopping;
static int failed;
static unsigned int frames;
static bool headless;
static uint32_t checksum;
static bool benchmark_finished;

static void stop_handler(int number)
{
    (void)number;
    stopping = 1;
}

#ifndef LVGL_HEADLESS_BUILD
static VB_POOL pool = VB_INVALID_POOLID;
static int panel_fd = -1, lock_fd = -1;
static bool sys_ready, vb_ready, panel_owned, vo_ready, layer_ready, channel_ready;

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
    /* VB initialization is reference-counted across SDK processes. */
    if (SDK(CVI_VB_Init()))
        return -1;
    vb_ready = true;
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

static int display_start(void)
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
    if (display_pool_start())
        return -1;
    VO_PUB_ATTR_S current;
    if (SDK(CVI_VO_GetPubAttr(0, &current)))
        return -1;
    /* GetPubAttr does not initialize the userspace context; SetPubAttr rejects
       an already enabled device before the panel is touched. */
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
    fprintf(stderr, "AUO620: enabling RGB888 output\n");
    if (SDK(CVI_VO_Enable(0)))
        return -1;
    vo_ready = true;
    VO_VIDEO_LAYER_ATTR_S layer = {
        .stDispRect = {0, 0, WIDTH, HEIGHT}, .stImageSize = {WIDTH, HEIGHT},
        .u32DispFrmRt = 60, .enPixFormat = PIXEL_FORMAT_RGB_888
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

static int display_frame(void)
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
        memcpy(mapping, framebuffer, FRAME_BYTES);
        VIDEO_FRAME_INFO_S frame = {
            .u32PoolId = pool,
            .stVFrame = {
                .u32Width = WIDTH, .u32Height = HEIGHT,
                .enPixelFormat = PIXEL_FORMAT_RGB_888,
                .enVideoFormat = VIDEO_FORMAT_LINEAR, .enCompressMode = COMPRESS_MODE_NONE,
                .u32Stride = {STRIDE, 0, 0}, .u32Length = {FRAME_BYTES, 0, 0},
                .u64PhyAddr = {address, 0, 0}, .u64PTS = lv_port_tick_ms() * 1000
            }
        };
        result = SDK(CVI_VO_SendFrame(0, 0, &frame, 1000));
        if (SDK(CVI_SYS_Munmap(mapping, FRAME_BYTES)))
            result = -1;
    }
    /* VO holds its own reference until scanout completes. */
    if (SDK(CVI_VB_ReleaseBlock(block)))
        result = -1;
    if (!result && frames == 0)
        result = backlight(1);
    return result;
}

static int display_stop(void)
{
    int result = 0;
    if (panel_owned && backlight(0))
        result = -1;
    if (channel_ready) {
        if (SDK(CVI_VO_DisableChn(0, 0)))
            result = -1;
    }
    if (layer_ready && SDK(CVI_VO_DisableVideoLayer(0)))
        result = -1;
    if (vo_ready && SDK(CVI_VO_Disable(0)))
        result = -1;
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
#endif

static void flush(lv_disp_drv_t *driver, const lv_area_t *area, lv_color_t *pixels)
{
    for (int y = area->y1; y <= area->y2; y++) {
        for (int x = area->x1; x <= area->x2; x++, pixels++) {
            uint8_t *output = framebuffer + y * STRIDE + x * 3;
            output[0] = pixels->ch.red;
            output[1] = pixels->ch.green;
            output[2] = pixels->ch.blue;
        }
    }
    if (lv_disp_flush_is_last(driver) && !failed) {
#ifndef LVGL_HEADLESS_BUILD
        if (!headless && display_frame())
            failed = 1;
#endif
        if (!failed) {
            frames++;
            if (headless) {
                uint32_t hash = 2166136261U;
                for (size_t i = 0; i < sizeof(framebuffer); i++)
                    hash = (hash ^ framebuffer[i]) * 16777619U;
                checksum = hash;
            }
        }
    }
    lv_disp_flush_ready(driver);
}

static void benchmark_completed(void)
{
    benchmark_finished = true;
    puts("Official benchmark completed; results remain on screen until Ctrl-C");
    fflush(stdout);
}

int main(int argc, char **argv)
{
    unsigned int seconds = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--help")) {
            puts("Official LVGL 8.3.11 performance benchmark (VO/MIPI)\n"
                 "Usage: lvgl-demo [--seconds 1..600]\n"
                 "       lvgl-demo --headless --seconds 1..600\n"
                 "No automatic startup. Confirm panel wiring/power first. Ctrl-C exits.");
            return 0;
        } else if (!strcmp(argv[i], "--hardware-checked")) {
            /* Accept older launch commands without requiring confirmation. */
        } else if (!strcmp(argv[i], "--headless")) {
            headless = true;
        } else if (!strcmp(argv[i], "--seconds") && i + 1 < argc) {
            char *end;
            errno = 0;
            unsigned long value = strtoul(argv[++i], &end, 10);
            if (errno || !*argv[i] || *end || value < 1 || value > 600) {
                fprintf(stderr, "--seconds requires 1..600\n");
                return 1;
            }
            seconds = (unsigned int)value;
        } else {
            fprintf(stderr, "Unknown/incomplete option: %s\n", argv[i]);
            return 1;
        }
    }
    if (headless && !seconds) {
        fprintf(stderr, "Headless rendering requires --seconds N\n");
        return 1;
    }
#ifdef LVGL_HEADLESS_BUILD
    if (!headless) {
        fprintf(stderr, "Host test build has no hardware backend\n");
        return 1;
    }
#else
    if (!headless && geteuid() != 0) {
        fprintf(stderr, "Hardware demo requires root on the RISC-V board\n");
        return 1;
    }
#endif
    signal(SIGINT, stop_handler);
    signal(SIGTERM, stop_handler);
    lv_init();
    lv_disp_draw_buf_t buffer;
    lv_disp_draw_buf_init(&buffer, draw_pixels, NULL, WIDTH * 64);
    lv_disp_drv_t driver;
    lv_disp_drv_init(&driver);
    driver.hor_res = WIDTH;
    driver.ver_res = HEIGHT;
    driver.draw_buf = &buffer;
    driver.flush_cb = flush;
    if (!lv_disp_drv_register(&driver)) {
        fprintf(stderr, "LVGL display allocation failed\n");
        return 1;
    }
#ifndef LVGL_HEADLESS_BUILD
    if (!headless && display_start()) {
        display_stop();
        return 1;
    }
#endif
    lv_demo_benchmark_set_finished_cb(benchmark_completed);
    lv_demo_benchmark();
    printf("Official LVGL benchmark: %s; Ctrl-C to stop\n",
           headless ? "headless rendering" : "AUO620 VO output");
    fflush(stdout);
    uint64_t start = lv_port_tick_ms();
    while (!stopping && !failed) {
        uint64_t now = lv_port_tick_ms();
        if (seconds && now - start >= (uint64_t)seconds * 1000)
            break;
        lv_timer_handler();
        struct timespec wait = { .tv_nsec = 5000000 };
        if (nanosleep(&wait, NULL) && errno != EINTR) {
            perror("LVGL wait");
            failed = 1;
        }
    }
    lv_demo_benchmark_close();
#ifndef LVGL_HEADLESS_BUILD
    if (!headless && display_stop())
        failed = 1;
#endif
    printf("Rendered frames: %u; checksum: %08" PRIx32 "\n", frames, checksum);
    if (!frames) {
        fprintf(stderr, "No LVGL frame rendered\n");
        failed = 1;
    }
    return failed ? EXIT_FAILURE : EXIT_SUCCESS;
}

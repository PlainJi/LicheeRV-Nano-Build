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
#include "../auo620-display.h"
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
static int display_frame(void)
{
    return auo620_display_rgb(framebuffer, lv_port_tick_ms() * 1000);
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
    if (!headless && auo620_display_start(PIXEL_FORMAT_RGB_888)) {
        auo620_display_stop();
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
    if (!headless && auo620_display_stop())
        failed = 1;
#endif
    printf("Rendered frames: %u; checksum: %08" PRIx32 "\n", frames, checksum);
    if (!frames) {
        fprintf(stderr, "No LVGL frame rendered\n");
        failed = 1;
    }
    return failed ? EXIT_FAILURE : EXIT_SUCCESS;
}

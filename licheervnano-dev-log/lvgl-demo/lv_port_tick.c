#define _POSIX_C_SOURCE 200809L
#include "lv_port_tick.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

uint64_t lv_port_tick_ms(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) {
        perror("clock_gettime");
        exit(EXIT_FAILURE);
    }
    return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

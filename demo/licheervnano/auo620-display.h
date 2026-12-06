#ifndef AUO620_DISPLAY_H
#define AUO620_DISPLAY_H

#include <stdint.h>
#include "cvi_vo.h"

int auo620_display_start(PIXEL_FORMAT_E format);
int auo620_display_frame(VIDEO_FRAME_INFO_S *frame);
int auo620_display_rgb(const uint8_t *pixels, uint64_t pts_us);
int auo620_display_blank(void);
int auo620_display_stop(void);

#endif

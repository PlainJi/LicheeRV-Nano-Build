#ifndef LV_CONF_H
#define LV_CONF_H

#define LV_COLOR_DEPTH 32
#define LV_MEM_SIZE (2U * 1024U * 1024U)
#define LV_DISP_DEF_REFR_PERIOD 33
#define LV_TICK_CUSTOM 1
#define LV_TICK_CUSTOM_INCLUDE "lv_port_tick.h"
#define LV_TICK_CUSTOM_SYS_TIME_EXPR ((uint32_t)lv_port_tick_ms())
#define LV_USE_LOG 1
#define LV_LOG_LEVEL LV_LOG_LEVEL_USER
#define LV_LOG_PRINTF 1
#define LV_FONT_MONTSERRAT_12 1
#define LV_FONT_MONTSERRAT_16 1
#define LV_FONT_MONTSERRAT_24 1
#define LV_FONT_MONTSERRAT_28 1
#define LV_FONT_DEFAULT &lv_font_montserrat_24
#define LV_USE_FONT_COMPRESSED 1
#define LV_USE_DEMO_BENCHMARK 1
#define LV_BUILD_EXAMPLES 0

#endif

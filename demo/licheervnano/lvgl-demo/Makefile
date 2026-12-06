SDK := $(abspath ../../..)
LVGL_DIR ?= $(SDK)/install/soc_sg2002_licheervnano_sd/development/lvgl-cache/lvgl-8.3.11
OUT ?= $(SDK)/install/soc_sg2002_licheervnano_sd/development/lvgl-demo
CROSS_COMPILE ?= $(SDK)/host-tools/gcc/riscv64-linux-musl-x86_64/bin/riscv64-unknown-linux-musl-
CC := $(CROSS_COMPILE)gcc
AR := $(CROSS_COMPILE)ar
CPPFLAGS := -I. -I$(LVGL_DIR) -DLV_CONF_INCLUDE_SIMPLE
CFLAGS := -O2 -Wall -Wextra -ffunction-sections -fdata-sections
LDFLAGS := -Wl,--gc-sections
ifeq ($(HOST_TEST),1)
CPPFLAGS += -DLVGL_HEADLESS_BUILD
LDLIBS := -lm -lpthread
else
CPPFLAGS += -I$(SDK)/middleware/v2/include \
	-I$(SDK)/osdrv/interdrv/v2/include/common/uapi \
	-I$(SDK)/osdrv/interdrv/v2/include/chip/mars/uapi \
	-I$(SDK)/middleware/v2/component/panel/sg200x
CFLAGS += -mcpu=c906fdv -march=rv64imafdcv0p7xthead -mabi=lp64d
LDFLAGS += -static -L$(SDK)/middleware/v2/lib
LDLIBS := -Wl,--start-group -lvpu -lsys -lmipi_tx -lmisc -Wl,--end-group -lm -lpthread -latomic
DISPLAY_OBJECT := $(OUT)/auo620-display.o
endif
SOURCES := $(shell find $(LVGL_DIR)/src $(LVGL_DIR)/demos/benchmark -name '*.c')
OBJECTS := $(patsubst $(LVGL_DIR)/%.c,$(OUT)/%.o,$(SOURCES))

.PHONY: all
all: $(OUT)/lvgl-demo

$(OUT)/lvgl-demo: $(OUT)/main.o $(OUT)/lv_port_tick.o $(DISPLAY_OBJECT) $(OUT)/liblvgl.a
	$(CC) $(LDFLAGS) -o $@ $^ $(LDLIBS)

$(OUT)/main.o $(OUT)/lv_port_tick.o: $(OUT)/%.o: %.c lv_conf.h
	mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -Werror -MMD -MP -c $< -o $@

$(OUT)/%.o: $(LVGL_DIR)/%.c lv_conf.h
	mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c $< -o $@

$(OUT)/liblvgl.a: $(OBJECTS)
	$(AR) rcs $@ $^

$(OUT)/auo620-display.o: ../auo620-display.c ../auo620-display.h
	mkdir -p $(@D)
	$(CC) $(CPPFLAGS) $(CFLAGS) -Werror -MMD -MP -c $< -o $@

-include $(OBJECTS:.o=.d) $(OUT)/main.d $(OUT)/lv_port_tick.d $(OUT)/auo620-display.d

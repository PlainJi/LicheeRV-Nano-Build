#!/usr/bin/env bash
set -euo pipefail
sdk=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
source_dir="$sdk/demo/licheervnano"
output="$sdk/install/soc_sg2002_licheervnano_sd/development/auo620-player"
compiler="$sdk/host-tools/gcc/riscv64-linux-musl-x86_64/bin/riscv64-unknown-linux-musl-gcc"
mkdir -p "$output"
"$compiler" -O2 -Wall -Wextra -Werror -static \
    -ffunction-sections -fdata-sections -Wl,--gc-sections \
    -mcpu=c906fdv -march=rv64imafdcv0p7xthead -mabi=lp64d \
    -I"$sdk/middleware/v2/include" \
    -I"$sdk/osdrv/interdrv/v2/include/common/uapi" \
    -I"$sdk/osdrv/interdrv/v2/include/chip/mars/uapi" \
    -I"$sdk/middleware/v2/component/panel/sg200x" \
    "$source_dir/auo620-video.c" "$source_dir/auo620-display.c" \
    "$source_dir/lvgl-demo/lv_port_tick.c" \
    -L"$sdk/middleware/v2/lib" -Wl,--start-group -lvdec -lvpu -lsys -lmipi_tx -lmisc \
    -Wl,--end-group -lm -lpthread -latomic -o "$output/auo620-video"
install -m 755 "$source_dir/auo620-player.py" "$output/auo620-player.py"
install -m 755 "$source_dir/auo620-video-start" "$output/auo620-video-start"
echo "Player: $output"

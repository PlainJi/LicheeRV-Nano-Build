#!/bin/sh
set -eu

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" != "--hardware-checked" ] || [ "$#" -gt 4 ]; then
    echo "Usage: sh $0 --hardware-checked [OUTPUT.h264] [SECONDS] [diagnostic|no-sharpen|low-gain|control]" >&2
    echo "Confirm camera wiring and stop other camera applications before recording." >&2
    exit 1
fi
if [ "$(id -u)" != 0 ] || [ "$(uname -m)" != riscv64 ] || [ "$(uname -r)" != "5.10.4-tag-" ]; then
    echo "Run as root on the matching RISC-V camera test image." >&2
    exit 1
fi
output=${2:-"/mnt/data/gc2093-$(date +%Y%m%d-%H%M%S).h264"}
seconds=${3:-60}
if [ "$#" -eq 4 ]; then
    exec "$test_dir/gc2093-photo" --gc2093-video "$test_dir/gc2093-photo.ini" "$output" "$seconds" "$4"
fi
exec "$test_dir/gc2093-photo" --gc2093-video "$test_dir/gc2093-photo.ini" "$output" "$seconds"

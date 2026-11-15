#!/bin/sh
set -eu

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" != "--hardware-checked" ] || [ "$#" -gt 3 ]; then
    echo "Usage: sh $0 --hardware-checked [--software-raw] [OUTPUT.ppm]" >&2
    echo "Confirm camera cable orientation, 3.3 V input and 1.8 V I/O before capturing." >&2
    exit 1
fi
if [ "$(id -u)" != 0 ] || [ "$(uname -m)" != riscv64 ] || [ "$(uname -r)" != "5.10.4-tag-" ]; then
    echo "Run as root on the matching RISC-V camera test image." >&2
    exit 1
fi
if [ "${2:-}" = "--software-raw" ]; then
    output=${3:-"/mnt/data/gc2093-$(date +%Y%m%d-%H%M%S).ppm"}
    exec python3 "$test_dir/gc2093-raw-preview.py" "$output"
fi
if [ "$#" -gt 2 ]; then
    echo "Unexpected argument" >&2
    exit 1
fi
output=${2:-"/mnt/data/gc2093-$(date +%Y%m%d-%H%M%S).ppm"}
exec "$test_dir/gc2093-photo" --gc2093-photo "$test_dir/gc2093-photo.ini" "$output"
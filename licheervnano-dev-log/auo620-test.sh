#!/bin/sh
set -eu

test_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mode=${1:-help}
case "$mode" in
    help)
        echo "Usage: sh $0 {install-driver|restore-driver|probe|bars|red|green|blue|black|off} --hardware-checked [seconds]"
        echo "Confirm cable pin order, power rails, RESET level and backlight current before testing."
        exit 0
        ;;
    install-driver|restore-driver|probe|bars|red|green|blue|black|off) ;;
    *) echo "Unknown mode: $mode" >&2; exit 1 ;;
esac
if [ "${2:-}" != "--hardware-checked" ]; then
    echo "Hardware confirmation required; do not test with the reversed cable." >&2
    exit 1
fi
if [ "$(id -u)" != 0 ] || [ "$(uname -m)" != riscv64 ]; then
    echo "Run on the RISC-V board as root." >&2
    exit 1
fi
if [ "$(uname -r)" != "5.10.4-tag-" ]; then
    echo "This package requires kernel 5.10.4-tag-; never force-load the module." >&2
    exit 1
fi
case "$mode" in
    install-driver|restore-driver)
        module="$test_dir/soph_mipi_tx.ko"
        if [ "$mode" = restore-driver ]; then
            module="$test_dir/original-soph_mipi_tx.ko"
        fi
        test -r "$module"
        control=/sys/class/misc/mipi-tx/device/backlight_gpio
        if [ -w "$control" ]; then
            echo 0 > "$control"
        fi
        if [ -d /sys/module/soph_mipi_tx ]; then
            rmmod soph_mipi_tx
        fi
        if [ "$mode" = install-driver ]; then
            insmod "$module" test_takeover=1 backlight_active=1
        else
            insmod "$module"
        fi
        echo "Module loaded. Run probe next; a successful load does not verify the screen."
        exit 0
        ;;
esac
if [ ! -w /sys/class/misc/mipi-tx/device/backlight_gpio ]; then
    echo "Matching driver/backlight control unavailable. Stop any boot splash or display process first." >&2
    echo "For an existing image, run install-driver with the hardware confirmation flag." >&2
    exit 1
fi
if [ ! -c /dev/mipi-tx ]; then
    echo "Missing /dev/mipi-tx; inspect dmesg and the SDK module load results." >&2
    exit 1
fi
exec "$test_dir/sample_dsi" --auo620-test "$mode" --seconds "${3:-30}"
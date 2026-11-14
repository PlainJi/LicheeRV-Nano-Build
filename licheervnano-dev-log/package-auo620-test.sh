#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

sdk=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export PATH="$sdk/buildroot/output/host/sbin:$PATH"
export LD_LIBRARY_PATH="$sdk/buildroot/output/host/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
base=${1:?Usage: package-auo620-test.sh BASE_IMAGE [OUTPUT_DIRECTORY]}
base=$(realpath "$base")
output=${2:-"$sdk/install/soc_sg2002_licheervnano_sd/development/auo620-test-$(date +%F-%H-%M-%S)"}
if [[ -e "$output" ]]; then
    echo "Output already exists; choose a new directory: $output" >&2
    exit 1
fi
geometry=$(python3 -c 'import struct,sys; from pathlib import Path; path=Path(sys.argv[1]); header=path.open("rb").read(512); assert header[510:512]==b"\x55\xaa"; entry=header[462:478]; assert entry[4]==0x83; start,count=struct.unpack_from("<II",entry,8); assert count>0 and (start+count)*512==path.stat().st_size; print(start*512,count*512)' "$base")
read -r root_offset root_size <<< "$geometry"
module="$sdk/osdrv/interdrv/v2/vo/soph_mipi_tx.ko"
program="$sdk/middleware/v2/sample/mipi_tx/sample_dsi"
test -r "$module"
test -x "$program"
python3 "$sdk/licheervnano-dev-log/check-auo620.py" --reference "$sdk/../hardware/lcd/AUO6.2-8394F-test自写.txt"
mkdir -p "$output/auo620-test"
rootfs="$output/rootfs-test.ext4"
dd if="$base" of="$rootfs" bs=512 skip=$((root_offset / 512)) count=$((root_size / 512)) status=progress
e2fsck -fn "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_mipi_tx.ko $output/auo620-test/original-soph_mipi_tx.ko" "$rootfs"
original_version=$(strings "$output/auo620-test/original-soph_mipi_tx.ko" | grep '^vermagic=')
test "$original_version" = "$(strings "$module" | grep '^vermagic=')"
test "$original_version" = 'vermagic=5.10.4-tag- preempt mod_unload riscv'
cp "$module" "$output/auo620-test/soph_mipi_tx.ko"
cp "$program" "$output/auo620-test/sample_dsi"
cp "$sdk/licheervnano-dev-log/auo620-test.sh" "$output/auo620-test/auo620-test.sh"
cp "$sdk/licheervnano-dev-log/auo620-validation.md" "$output/auo620-test/README.md"
debugfs -w -R 'mkdir /opt/auo620-test' "$rootfs"
for name in sample_dsi auo620-test.sh soph_mipi_tx.ko original-soph_mipi_tx.ko README.md; do
    debugfs -w -R "write $output/auo620-test/$name /opt/auo620-test/$name" "$rootfs"
done
debugfs -w -R 'set_inode_field /opt/auo620-test/sample_dsi mode 0100755' "$rootfs"
debugfs -w -R 'rm /mnt/system/ko/soph_mipi_tx.ko' "$rootfs"
debugfs -w -R "write $module /mnt/system/ko/soph_mipi_tx.ko" "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_mipi_tx.ko $output/module-readback.ko" "$rootfs"
cmp "$module" "$output/module-readback.ko"
debugfs -R "dump /opt/auo620-test/sample_dsi $output/program-readback" "$rootfs"
cmp "$program" "$output/program-readback"
debugfs -R 'stat /opt/auo620-test/sample_dsi' "$rootfs" 2>&1 | grep 'Mode:  0755'
e2fsck -fn "$rootfs"
image="$output/auo620-2lane-test.img"
cp --reflink=auto --sparse=always "$base" "$image"
dd if="$rootfs" of="$image" bs=512 seek=$((root_offset / 512)) conv=notrunc,sparse status=progress
cmp -n "$root_offset" "$base" "$image"
cmp -n "$root_size" -i "$root_offset:0" "$image" "$rootfs"
test "$(stat -c %s "$image")" = "$(stat -c %s "$base")"
tar -czf "$output/auo620-test.tar.gz" -C "$output" auo620-test
(cd "$output" && sha256sum auo620-2lane-test.img auo620-test.tar.gz auo620-test/* > SHA256SUMS)
echo "Package: $output/auo620-test.tar.gz"
echo "Image: $image"
echo "Checks passed: command table, module vermagic, injected file readback, ext4, unchanged boot/partition area and image payload."
echo "No SD card write or physical panel test has been performed."
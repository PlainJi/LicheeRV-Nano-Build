#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

sdk=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
export PATH="$sdk/buildroot/output/host/sbin:$PATH"
export PATH="$sdk/buildroot/output/host/bin:$PATH"
export LD_LIBRARY_PATH="$sdk/buildroot/output/host/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
base=${1:?Usage: package-auo620-test.sh BASE_IMAGE [OUTPUT_DIRECTORY]}
base=$(realpath "$base")
camera=${GC2093_CAMERA_TEST:-1}
LVGL_DEMO=${LVGL_DEMO:-1}
AUO620_VIDEO=${AUO620_VIDEO:-1}
for option in "$camera" "$LVGL_DEMO" "$AUO620_VIDEO"; do
    case "$option" in
        0|1) ;;
        *) echo "GC2093_CAMERA_TEST, LVGL_DEMO and AUO620_VIDEO must be 0 or 1" >&2; exit 1 ;;
    esac
done
label=auo620-2lane-test
if [[ "$camera" == 1 ]]; then
    label=gc2093-photo-test
fi
if [[ "$LVGL_DEMO" == 1 ]]; then
    label="$label-lvgl-benchmark"
fi
output=${2:-"$sdk/install/soc_sg2002_licheervnano_sd/development/$label-$(date +%F)"}
output=$(realpath -m "$output")
image_dir="$sdk/install/soc_sg2002_licheervnano_sd/images"
image_name="${GC2093_IMAGE_NAME:-$(date +%F)-$label.img}"
image="$image_dir/$image_name"
ssh_keys=${SSH_AUTHORIZED_KEYS_FILE:-}
if [[ -n "$ssh_keys" ]]; then
    ssh_keys=$(realpath "$ssh_keys")
    python3 - "$ssh_keys" <<'PY'
import base64
from pathlib import Path
import struct
import sys

keys = 0
if any(character in sys.argv[1] for character in '\n\r"\\'):
    raise SystemExit("SSH_AUTHORIZED_KEYS_FILE path contains unsupported characters")
for line in Path(sys.argv[1]).read_text().splitlines():
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    fields = line.split()
    if len(fields) < 2 or fields[0] not in (
        "ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256",
        "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
    ):
        raise SystemExit("SSH_AUTHORIZED_KEYS_FILE must contain plain public keys, never private keys")
    blob = base64.b64decode(fields[1], validate=True)
    if len(blob) < 4:
        raise SystemExit("Invalid SSH public key")
    length = struct.unpack(">I", blob[:4])[0]
    if blob[4:4 + length] != fields[0].encode() or len(blob) <= 4 + length:
        raise SystemExit("Invalid SSH public key")
    keys += 1
if not keys:
    raise SystemExit("SSH_AUTHORIZED_KEYS_FILE contains no public keys")
PY
fi
if [[ -e "$output" ]]; then
    echo "Output already exists; choose a new directory: $output" >&2
    exit 1
fi
test ! -e "$image"
geometry=$(python3 -c 'import struct,sys; from pathlib import Path; path=Path(sys.argv[1]); header=path.open("rb").read(512); assert header[510:512]==b"\x55\xaa"; boot=header[446:462]; entry=header[462:478]; assert boot[4] in (0xb,0xc,0xe) and entry[4]==0x83; boot_start,boot_count=struct.unpack_from("<II",boot,8); start,count=struct.unpack_from("<II",entry,8); assert count>0 and boot_count>0 and boot_start+boot_count<=start and (start+count)*512==path.stat().st_size; print(boot_start*512,boot_count*512,start*512,count*512)' "$base")
read -r boot_offset boot_size root_offset root_size <<< "$geometry"
module="$sdk/osdrv/interdrv/v2/vo/soph_mipi_tx.ko"
vo_module="$sdk/osdrv/interdrv/v2/vo/soph_vo.ko"
vpss_module="$sdk/osdrv/interdrv/v2/vpss/soph_vpss.ko"
program="$sdk/middleware/v2/sample/mipi_tx/sample_dsi"
test -r "$module"
test -r "$vo_module"
test -r "$vpss_module"
test -x "$program"
python3 "$sdk/demo/licheervnano/check-auo620.py" --reference "$sdk/../hardware/lcd/AUO6.2-8394F-test自写.txt"
python3 "$sdk/demo/licheervnano/check-auo620-driver.py"
python3 "$sdk/demo/licheervnano/check-auo620-startup.py"
if [[ "$AUO620_VIDEO" == 1 ]]; then
    python3 "$sdk/demo/licheervnano/check-auo620-video.py"
fi
mkdir -p "$(dirname "$output")" "$image_dir"
work=$(mktemp -d "$(dirname "$output")/.camera-package.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
package_dir="$work/package"
mkdir -p "$package_dir/auo620-test"
rootfs="$work/rootfs-test.ext4"
dd if="$base" of="$rootfs" bs=512 skip=$((root_offset / 512)) count=$((root_size / 512)) status=progress
e2fsck -fn "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_mipi_tx.ko $package_dir/auo620-test/original-soph_mipi_tx.ko" "$rootfs"
original_version=$(strings "$package_dir/auo620-test/original-soph_mipi_tx.ko" | grep '^vermagic=')
test "$original_version" = "$(strings "$module" | grep '^vermagic=')"
test "$original_version" = "$(strings "$vo_module" | grep '^vermagic=')"
test "$original_version" = "$(strings "$vpss_module" | grep '^vermagic=')"
test "$original_version" = 'vermagic=5.10.4-tag- preempt mod_unload riscv'
cp "$module" "$package_dir/auo620-test/soph_mipi_tx.ko"
cp "$vpss_module" "$package_dir/auo620-test/soph_vpss.ko"
cp "$program" "$package_dir/auo620-test/sample_dsi"
cp "$sdk/demo/licheervnano/auo620-test.sh" "$package_dir/auo620-test/auo620-test.sh"
cp "$sdk/licheervnano-dev-log/auo620-validation.md" "$package_dir/auo620-test/README.md"
if ! debugfs -R 'stat /opt/auo620-test' "$rootfs" 2>&1 | grep -F 'Type: directory' >/dev/null; then
    debugfs -w -R 'mkdir /opt/auo620-test' "$rootfs"
fi
for name in sample_dsi auo620-test.sh soph_mipi_tx.ko soph_vpss.ko original-soph_mipi_tx.ko README.md; do
    debugfs -w -R "rm /opt/auo620-test/$name" "$rootfs"
    debugfs -w -R "write $package_dir/auo620-test/$name /opt/auo620-test/$name" "$rootfs"
done
debugfs -w -R 'set_inode_field /opt/auo620-test/sample_dsi mode 0100755' "$rootfs"
debugfs -w -R 'rm /mnt/system/ko/soph_mipi_tx.ko' "$rootfs"
debugfs -w -R "write $module /mnt/system/ko/soph_mipi_tx.ko" "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_mipi_tx.ko $work/module-readback.ko" "$rootfs"
cmp "$module" "$work/module-readback.ko"
debugfs -w -R 'rm /mnt/system/ko/soph_vo.ko' "$rootfs"
debugfs -w -R "write $vo_module /mnt/system/ko/soph_vo.ko" "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_vo.ko $work/vo-readback.ko" "$rootfs"
cmp "$vo_module" "$work/vo-readback.ko"
debugfs -w -R 'rm /mnt/system/ko/soph_vpss.ko' "$rootfs"
debugfs -w -R "write $vpss_module /mnt/system/ko/soph_vpss.ko" "$rootfs"
debugfs -R "dump /mnt/system/ko/soph_vpss.ko $work/vpss-readback.ko" "$rootfs"
cmp "$vpss_module" "$work/vpss-readback.ko"
debugfs -R "dump /opt/auo620-test/sample_dsi $work/program-readback" "$rootfs"
cmp "$program" "$work/program-readback"
debugfs -R 'stat /opt/auo620-test/sample_dsi' "$rootfs" 2>&1 | grep 'Mode:  0755'
for name in S00kmod S04backlight; do
    script="$sdk/buildroot/board/cvitek/SG200X/overlay/etc/init.d/$name"
    sh -n "$script"
    debugfs -w -R "rm /etc/init.d/$name" "$rootfs"
    debugfs -w -R "write $script /etc/init.d/$name" "$rootfs"
    debugfs -w -R "set_inode_field /etc/init.d/$name mode 0100755" "$rootfs"
    debugfs -R "dump /etc/init.d/$name $work/display-startup-readback" "$rootfs"
    cmp "$script" "$work/display-startup-readback"
done
if [[ "$LVGL_DEMO" == 1 ]]; then
    demo="$sdk/install/soc_sg2002_licheervnano_sd/development/lvgl-demo"
    test -x "$demo/lvgl-demo"
    test -s "$demo/LVGL-LICENCE.txt"
    readelf -h "$demo/lvgl-demo" | grep -F 'RISC-V'
    readelf -Ws "$demo/lvgl-demo" | grep -E 'FUNC.* lv_demo_benchmark$'
    if readelf -l "$demo/lvgl-demo" | grep -q INTERP; then
        echo "LVGL demo must be statically linked" >&2
        exit 1
    fi
    mkdir -p "$package_dir/lvgl-demo"
    cp "$demo/lvgl-demo" "$demo/LVGL-LICENCE.txt" "$package_dir/lvgl-demo/"
    if ! debugfs -R 'stat /opt/lvgl-demo' "$rootfs" 2>&1 | grep -F 'Type: directory' >/dev/null; then
        debugfs -w -R 'mkdir /opt/lvgl-demo' "$rootfs"
    fi
    for name in lvgl-demo LVGL-LICENCE.txt; do
        debugfs -w -R "rm /opt/lvgl-demo/$name" "$rootfs"
        debugfs -w -R "write $demo/$name /opt/lvgl-demo/$name" "$rootfs"
        debugfs -R "dump /opt/lvgl-demo/$name $work/lvgl-readback" "$rootfs"
        cmp "$demo/$name" "$work/lvgl-readback"
        rm "$work/lvgl-readback"
    done
    debugfs -w -R 'set_inode_field /opt/lvgl-demo/lvgl-demo mode 0100755' "$rootfs"
fi
if [[ "$AUO620_VIDEO" == 1 ]]; then
    player="$sdk/install/soc_sg2002_licheervnano_sd/development/auo620-player"
    test -x "$player/auo620-video"
    readelf -h "$player/auo620-video" | grep -F 'RISC-V'
    if readelf -l "$player/auo620-video" | grep -q INTERP; then
        echo "Video player must be statically linked" >&2
        exit 1
    fi
    mkdir -p "$package_dir/auo620-player"
    if ! debugfs -R 'stat /opt/auo620-player' "$rootfs" 2>&1 | grep -F 'Type: directory' >/dev/null; then
        debugfs -w -R 'mkdir /opt/auo620-player' "$rootfs"
    fi
    for name in auo620-video auo620-player.py auo620-video-start; do
        cp "$player/$name" "$package_dir/auo620-player/$name"
        debugfs -w -R "rm /opt/auo620-player/$name" "$rootfs"
        debugfs -w -R "write $player/$name /opt/auo620-player/$name" "$rootfs"
        debugfs -w -R "set_inode_field /opt/auo620-player/$name mode 0100755" "$rootfs"
        debugfs -R "dump /opt/auo620-player/$name $work/video-readback" "$rootfs"
        cmp "$player/$name" "$work/video-readback"
        rm "$work/video-readback"
    done
    for path in etc/init.d/S98auo620-video etc/auo620-video.conf; do
        script="$sdk/buildroot/board/cvitek/SG200X/overlay/$path"
        sh -n "$script"
        cp "$script" "$package_dir/auo620-player/$(basename "$path")"
        debugfs -w -R "rm /$path" "$rootfs"
        debugfs -w -R "write $script /$path" "$rootfs"
        debugfs -R "dump /$path $work/video-readback" "$rootfs"
        cmp "$script" "$work/video-readback"
        rm "$work/video-readback"
    done
    debugfs -w -R 'set_inode_field /etc/init.d/S98auo620-video mode 0100755' "$rootfs"
fi
if [[ "$camera" == 1 ]]; then
    python3 "$sdk/demo/licheervnano/check-gc2093-photo.py"
    python3 "$sdk/demo/licheervnano/check-gc2093-video.py"
    python3 "$sdk/demo/licheervnano/check-gc2093-snapshot.py"
    python3 "$sdk/demo/licheervnano/check-gc2093-web.py"
    python3 "$sdk/demo/licheervnano/check-camera-profiles.py"
    rx_module="$sdk/osdrv/interdrv/v2/cif/soph_mipi_rx.ko"
    test "$original_version" = "$(strings "$rx_module" | grep '^vermagic=')"
    grep -q -- '-DGC2093_EXTERNAL_CLOCK' "$sdk/u-boot-2021.10/build/sg2002_licheervnano_sd/board/cvitek/mars/.board.o.cmd"
    strings "$sdk/middleware/v2/sample/sensor_test/sensor_test" | grep -F 'GC2093 external 24MHz candidate'
    mkdir -p "$package_dir/gc2093-test"
    cp "$sdk/middleware/v2/sample/sensor_test/sensor_test" "$package_dir/gc2093-test/gc2093-photo"
    cp "$rx_module" "$package_dir/gc2093-test/soph_mipi_rx.ko"
    cp "$sdk/demo/licheervnano/gc2093-photo.ini" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-photo.sh" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-video.sh" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-ctl.sh" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-web.py" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-web.html" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-web-start" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/gc2093-raw-preview.py" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/os04a10-photo.ini" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/camera-setup" "$package_dir/gc2093-test/"
    cp "$sdk/demo/licheervnano/camera-select" "$package_dir/gc2093-test/"
    cp "$sdk/licheervnano-dev-log/gc2093-validation.md" "$package_dir/gc2093-test/README.md"
    if ! debugfs -R 'stat /opt/gc2093-test' "$rootfs" 2>&1 | grep -F 'Type: directory' >/dev/null; then
        debugfs -w -R 'mkdir /opt/gc2093-test' "$rootfs"
    fi
    for name in gc2093-photo soph_mipi_rx.ko gc2093-photo.ini gc2093-photo.sh gc2093-video.sh gc2093-ctl.sh gc2093-web.py gc2093-web.html gc2093-web-start gc2093-raw-preview.py os04a10-photo.ini camera-setup camera-select README.md; do
        debugfs -w -R "rm /opt/gc2093-test/$name" "$rootfs"
        debugfs -w -R "write $package_dir/gc2093-test/$name /opt/gc2093-test/$name" "$rootfs"
        debugfs -R "dump /opt/gc2093-test/$name $work/readback" "$rootfs"
        cmp "$package_dir/gc2093-test/$name" "$work/readback"
        rm "$work/readback"
    done
    debugfs -w -R 'set_inode_field /opt/gc2093-test/gc2093-photo mode 0100755' "$rootfs"
    debugfs -w -R 'set_inode_field /opt/gc2093-test/gc2093-web-start mode 0100755' "$rootfs"
    debugfs -w -R 'set_inode_field /opt/gc2093-test/camera-setup mode 0100755' "$rootfs"
    debugfs -w -R 'set_inode_field /opt/gc2093-test/camera-select mode 0100755' "$rootfs"
    debugfs -w -R 'rm /mnt/system/ko/soph_mipi_rx.ko' "$rootfs"
    debugfs -w -R "write $rx_module /mnt/system/ko/soph_mipi_rx.ko" "$rootfs"
    debugfs -R "dump /mnt/system/ko/soph_mipi_rx.ko $work/rx-readback" "$rootfs"
    cmp "$rx_module" "$work/rx-readback"
    cp "$sdk/buildroot/board/cvitek/SG200X/overlay/mnt/system/ko/loadsystemko.sh" "$work/loadsystemko.sh"
    sh -n "$work/loadsystemko.sh"
    debugfs -w -R 'rm /mnt/system/ko/loadsystemko.sh' "$rootfs"
    debugfs -w -R "write $work/loadsystemko.sh /mnt/system/ko/loadsystemko.sh" "$rootfs"
    debugfs -R "dump /mnt/system/ko/loadsystemko.sh $work/loadsystemko-readback" "$rootfs"
    cmp "$work/loadsystemko.sh" "$work/loadsystemko-readback"
    debugfs -w -R 'rm /etc/gc2093-photo.ini' "$rootfs"
    debugfs -w -R "write $sdk/demo/licheervnano/gc2093-photo.ini /etc/gc2093-photo.ini" "$rootfs"
    debugfs -R "dump /etc/gc2093-photo.ini $work/camera-config-readback" "$rootfs"
    cmp "$sdk/demo/licheervnano/gc2093-photo.ini" "$work/camera-config-readback"
    for name in S02config S31rndis_internet S99gc2093-web; do
        script="$sdk/buildroot/board/cvitek/SG200X/overlay/etc/init.d/$name"
        sh -n "$script"
        debugfs -w -R "rm /etc/init.d/$name" "$rootfs"
        debugfs -w -R "write $script /etc/init.d/$name" "$rootfs"
        debugfs -w -R "set_inode_field /etc/init.d/$name mode 0100755" "$rootfs"
        debugfs -R "dump /etc/init.d/$name $work/startup-readback" "$rootfs"
        cmp "$script" "$work/startup-readback"
        debugfs -R "stat /etc/init.d/$name" "$rootfs" 2>&1 | grep 'Mode:  0755'
    done
fi
# Apply the local timezone even when reusing an older base image.
timezone=Asia/Shanghai
printf '%s\n' "$timezone" > "$work/timezone"
debugfs -R "dump /usr/share/zoneinfo/$timezone $work/zoneinfo-readback" "$rootfs"
test -s "$work/zoneinfo-readback"
debugfs -w -R 'rm /etc/localtime' "$rootfs"
debugfs -w -R "symlink /etc/localtime ../usr/share/zoneinfo/$timezone" "$rootfs"
debugfs -w -R 'rm /etc/timezone' "$rootfs"
printf 'cd /etc\nwrite "%s" timezone\n' "$work/timezone" |
    debugfs -w -f /dev/stdin "$rootfs"
debugfs -R "dump /etc/timezone $work/timezone-readback" "$rootfs"
cmp "$work/timezone" "$work/timezone-readback"
debugfs -R 'stat /etc/localtime' "$rootfs" 2>&1 |
    grep -F "Fast link dest: \"../usr/share/zoneinfo/$timezone\""
if [[ -n "$ssh_keys" ]]; then
    if ! debugfs -R 'stat /root/.ssh' "$rootfs" 2>&1 | grep -F 'Type: directory' >/dev/null; then
        debugfs -w -R 'mkdir /root/.ssh' "$rootfs"
    fi
    debugfs -w -R 'set_inode_field /root/.ssh mode 040700' "$rootfs"
    debugfs -w -R 'set_inode_field /root/.ssh uid 0' "$rootfs"
    debugfs -w -R 'set_inode_field /root/.ssh gid 0' "$rootfs"
    debugfs -w -R 'rm /root/.ssh/authorized_keys' "$rootfs"
    printf 'cd /root/.ssh\nwrite "%s" authorized_keys\n' "$ssh_keys" |
        debugfs -w -f /dev/stdin "$rootfs"
    debugfs -w -R 'set_inode_field /root/.ssh/authorized_keys mode 0100600' "$rootfs"
    debugfs -w -R 'set_inode_field /root/.ssh/authorized_keys uid 0' "$rootfs"
    debugfs -w -R 'set_inode_field /root/.ssh/authorized_keys gid 0' "$rootfs"
    debugfs -R "dump /root/.ssh/authorized_keys $work/ssh-keys-readback" "$rootfs"
    cmp "$ssh_keys" "$work/ssh-keys-readback"
    debugfs -R 'stat /root/.ssh' "$rootfs" 2>&1 | grep 'Mode:  0700'
    debugfs -R 'stat /root/.ssh/authorized_keys' "$rootfs" 2>&1 | grep 'Mode:  0600'
fi
e2fsck -fn "$rootfs"
staged_image="$work/test.img"
cp --reflink=auto --sparse=always "$base" "$staged_image"
dd if="$rootfs" of="$staged_image" bs=512 seek=$((root_offset / 512)) conv=notrunc,sparse status=progress
if [[ "$camera" == 1 ]]; then
    boot_fit="$sdk/install/soc_sg2002_licheervnano_sd/rawimages/boot.sd"
    python3 - "$boot_fit" <<'PY'
from pathlib import Path
import struct
import sys

path = Path(sys.argv[1])
with path.open("rb") as source:
    header = source.read(40)
if len(header) != 40 or header[:4] != b"\xd0\x0d\xfe\xed":
    raise SystemExit("SD boot.sd requires raw FIT, not a CIMG flashing container")
magic, size, structure, strings, reserve, version, compatible, cpu, strings_size, structure_size = struct.unpack(">10I", header)
if not (40 <= size <= path.stat().st_size and version >= 17 and compatible <= 17
        and 40 <= structure < size and structure + structure_size <= size
        and 40 <= strings <= size and strings + strings_size <= size
        and 40 <= reserve < size and reserve % 8 == 0):
    raise SystemExit("Invalid raw FIT header for SD boot.sd")
PY
    mcopy -o -i "$staged_image@@$boot_offset" "$boot_fit" ::boot.sd
    mcopy -i "$staged_image@@$boot_offset" ::boot.sd "$work/boot-readback.sd"
    cmp "$boot_fit" "$work/boot-readback.sd"
    mcopy -o -i "$staged_image@@$boot_offset" "$sdk/install/soc_sg2002_licheervnano_sd/fip.bin" ::fip.bin
    mcopy -i "$staged_image@@$boot_offset" ::fip.bin "$work/fip-readback.bin"
    cmp "$sdk/install/soc_sg2002_licheervnano_sd/fip.bin" "$work/fip-readback.bin"
    mdir -i "$staged_image@@$boot_offset" ::
    cmp -n "$boot_offset" "$base" "$staged_image"
else
    cmp -n "$root_offset" "$base" "$staged_image"
fi
cmp -n "$root_size" -i "$root_offset:0" "$staged_image" "$rootfs"
test "$(stat -c %s "$staged_image")" = "$(stat -c %s "$base")"
tar -czf "$package_dir/auo620-test.tar.gz" -C "$package_dir" auo620-test
if [[ "$camera" == 1 ]]; then
    tar -czf "$package_dir/gc2093-test.tar.gz" -C "$package_dir" gc2093-test
fi
if [[ "$AUO620_VIDEO" == 1 ]]; then
    tar -czf "$package_dir/auo620-player.tar.gz" -C "$package_dir" auo620-player
fi
mv -n "$staged_image" "$image"
mv -T "$package_dir" "$output"
(cd "$output" && sha256sum "../../images/$image_name" *.tar.gz auo620-test/* > SHA256SUMS)
if [[ "$LVGL_DEMO" == 1 ]]; then
    (cd "$output" && sha256sum lvgl-demo/* >> SHA256SUMS)
fi
if [[ "$AUO620_VIDEO" == 1 ]]; then
    (cd "$output" && sha256sum auo620-player/* >> SHA256SUMS)
fi
if [[ "$camera" == 1 ]]; then
    (cd "$output" && sha256sum gc2093-test/* >> SHA256SUMS)
fi
echo "Packages: $output"
echo "Image: $image"
echo "Checks passed: command table, module vermagic, injected file readback, ext4, partition table and image payload."
echo "No SD card write or physical panel test has been performed."
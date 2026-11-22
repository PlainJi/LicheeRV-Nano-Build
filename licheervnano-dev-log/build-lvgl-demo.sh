#!/usr/bin/env bash
set -euo pipefail
sdk=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cache="$sdk/install/soc_sg2002_licheervnano_sd/development/lvgl-cache"
archive="$cache/lvgl-v8.3.11.tar.gz"
mkdir -p "$cache"
if [[ ! -f "$archive" ]]; then
    curl -fL --retry 2 https://codeload.github.com/lvgl/lvgl/tar.gz/refs/tags/v8.3.11 -o "$archive"
fi
printf '%s  %s\n' 83b7325a4b78cbb19a39f3ac75346c8086926d7faeab5ff2d825c20da0bbdb46 "$archive" | sha256sum -c -
if [[ ! -d "$cache/lvgl-8.3.11" ]]; then
    tar -xzf "$archive" -C "$cache"
fi
cd "$sdk/licheervnano-dev-log/lvgl-demo"
make -j2 "$@"
output="$sdk/install/soc_sg2002_licheervnano_sd/development/lvgl-demo"
cp "$cache/lvgl-8.3.11/LICENCE.txt" "$output/LVGL-LICENCE.txt"
echo "Manual executable: $output/lvgl-demo"

#!/usr/bin/env bash
set -eo pipefail
sdk=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$sdk"
source build/cvisetup.sh
defconfig sg2002_licheervnano_sd
cd "$sdk/middleware/v2/sample/sensor_test"
make -B -j2 GC2093_PHOTO=1 SAMPLE_STATIC=1 \
    SENSOR0_TYPE=GCORE_GC2093_MIPI_2M_30FPS_10BIT
output="$sdk/install/soc_sg2002_licheervnano_sd/development/camera-web"
mkdir -p "$output"
install -m 755 sensor_test "$output/gc2093-photo"
echo "Camera backend: $output/gc2093-photo"

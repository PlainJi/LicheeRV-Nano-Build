# AUO 6.2-inch HX8394-F two-lane validation

## Status and limits

This is an experimental bring-up package, not a validated panel driver.
The module and static RISC-V executable have been cross-compiled. The 18-command
table has been checked against the supplied manufacturer script. On November 22,
the user visually confirmed complete color bars and red/green/blue/black output,
plus backlight shutdown. Panel ID communication, backlight current and long-term
stability remain unverified. Target execution under host QEMU was not successful (illegal
instruction); that is not evidence of a failure on the C906 board.

The candidate retains manufacturer power, GIP and Gamma data, omits the
parameterless C3 command, and changes BA's first parameter from 0x73 to 0x71.
The latter is inferred from HX8394 two-lane examples, not confirmed by a complete
register specification for this module. No OTP programming commands are used.

Candidate RGB888 video settings: 720x1280 active; HSA/HBP/HFP = 6/144/136;
VSA/VBP/VFP = 4/10/10; pixel clock = 78709 kHz; approximately 60 Hz and
944.508 Mbps per data lane before SDK timing adjustments. Horizontal values
assume the test-board byte quantities can be divided by three; this assumption
and whether sync is included in the specification's porch values need physical
validation. PHY prepare/zero/trail = 6/32/1 are SDK starting values, not
manufacturer-certified values at this rate. Increasing VFP alone does not
reduce the instantaneous lane rate.

The Nano mapping is PHY0=D0, PHY1=CLK, PHY2=D1, with no P/N inversion.
D2/D3 are not routed. These are candidates for the supplied Nano schematic;
verify the actual board revision and cable before applying power.

## Before connecting

- Disconnect USB and every other power source before replacing the cable.
- Verify pin-to-pin cable continuity, connector contact orientation and pin 1.
- Verify 1.8 V on pins 26/29, 3.3 V on pins 30/31, and RESET voltage compatibility.
- Resolve the specification's external +/-5.4 V bias requirements versus the
  supplied 1.8 V/3.3 V pin definition; never apply bias voltage to arbitrary pins.
- Confirm the board backlight driver and current-setting resistor suit the
  actual LED string. The supplied specification lists 9.6 V at 100 mA; this
  package does not regulate LED current or certify that the board meets it.
- Previously reversed connection may have caused damage; an initialization
  failure must not automatically be attributed to software.

## Package choices

`auo620-2lane-test.img` is based on the existing November 8 resizefs-guard image.
The boot components, partition geometry and RNDIS settings are preserved.
The MIPI, VPSS and VO modules are replaced and `/opt/auo620-test` is added.
The current packager also updates `S00kmod` and `S04backlight`: when the AUO620
package is present, MIPI TX loads with `test_takeover=1 backlight_active=1`;
the backlight stays off and the PWM startup step is skipped. Older test images
required manual driver installation. There is no automatic panel initialization
or test on boot. The original module is retained in the test directory.
Stop any application or boot splash using VO before testing.

Current packaging includes the camera/Web demo and official LVGL 8.3.11
`lv_demo_benchmark` by default, with its MIT license and without display autostart.
Explicit `GC2093_CAMERA_TEST=0` or `LVGL_DEMO=0` selects a reduced package.
See the development README for build
and manual execution commands. The demo and `sample_dsi` share a display lock;
they do not acquire the camera's VI/VPSS pipeline.
Pattern tests enable the VO layer to clear the black window mask left by an
exited display application, then disable the layer on cleanup. The updated
program has been visually validated with full colorbars after running LVGL.
The VO update fixes missing per-file context when the camera has already opened
VO: older modules can hang on a second process's shared-context mmap. LVGL uses
the required minimum of three display buffers. Updating a live VO module requires
stopping all consumers or rebooting; never force-unload it.

`auo620-test.tar.gz` can instead be copied to the matching existing firmware.
It contains the program, matching MIPI/VPSS modules, original MIPI module, wrapper and this
document. The kernel must be `5.10.4-tag-`. Never use force-load options.
This standalone tarball does not update VO; using LVGL concurrently with the
camera on old firmware also requires the rebuilt VO module.

Example transfer (RNDIS address from the existing image; confirm it is reachable):

```sh
scp auo620-test.tar.gz root@192.168.2.9:/root/
ssh root@192.168.2.9
cd /root
tar -xzf auo620-test.tar.gz
cd auo620-test
sh auo620-test.sh install-driver
```

`install-driver` explicitly takes over boot display timing and switches the
schematic-verified Nano PWR_GPIO2 pad from PWM10 to GPIO. The driver validates
the GPIO controller, pin and mux before changing it. The Nano AW9962 backlight
CTRL signal is active high; the wrapper overrides old device-tree polarity.
Normal module loading without `test_takeover=1` does not change the pinmux.
Do not restart an old firmware's `S04backlight` during a test: it reclaims the
pad as PWM10. The updated script skips PWM when the AUO620 package is installed.

For an existing firmware, `install-driver` replaces only MIPI, not shared VPSS.
Updating VPSS requires stopping camera/display consumers and unloading dependent
modules first; do not force unload it or interrupt an active recording.

Module installation here is temporary. It does not overwrite the original
firmware's module file. If unloading fails, stop the display owner first; do not
force unload. A reboot of the old image restores its original module.

## On-board tests

For a current image, MIPI TX is already loaded at boot; omit `install-driver`.
For an older test image, install it manually:

```sh
ssh root@192.168.2.9
cd /opt/auo620-test
uname -r
sh auo620-test.sh install-driver
sh auo620-test.sh probe
```

`probe` turns backlight off, configures the host and resets the panel, then reads
three bytes using DCS 0x04 with BTA. It does not send the manufacturer initialization
or start video. All-zero/all-FF replies are treated as inconclusive failures.
Any other reply verifies a response only, not the exact module or two-lane video.
The original SDK falsely returned success on BTA timeout and copied an
uninitialized read buffer. Initial `08 0f 5f` output on November 22 was not a
verified panel response. The updated MIPI driver zeroes the buffer and VPSS
returns `-ETIMEDOUT`; the panel ID probe still fails despite working visible video.
On failure, inspect power, reset, D0 mapping and BTA; do not sweep voltages or
power/Gamma registers. BTA failure alone cannot prove the panel is damaged.

Only after the hardware checks and communication investigation:

```sh
sh auo620-test.sh bars 10
sh auo620-test.sh red 10
sh auo620-test.sh green 10
sh auo620-test.sh blue 10
sh auo620-test.sh black 10
sh auo620-test.sh off
```

Duration is 1..600 seconds, default 30. SIGINT/SIGTERM during the pattern loop
request cleanup. The test uses VO hardware patterns, not a camera, framebuffer
or image file. Successful return means API calls completed; only visual
inspection can confirm that the panel displayed the intended pattern.
The test turns off backlight, sends display-off/sleep-in, waits, and stops video.
The original SDK custom-color path made `black` appear white: actual pattern RGB
registers retained full intensity from preceding patterns. Updated VPSS sets
these registers; the user confirmed black after the fix. Loading VPSS required
an approved brief camera-service pause because camera and display share it;
camera output recovered to about 30 fps without changing sensor RESET/MCLK.
Forced termination, kernel faults or power loss cannot guarantee cleanup.

Record ID bytes, `uname -a`, `/proc/modules`, `dmesg`, the exact command and exit
code, plus photos/video of each pattern. Inspect `/sys/class/misc/mipi-tx/device/backlight_gpio`.
If that interface is absent or unavailable, check module loading, device-tree
GPIOs and a running boot splash; do not bypass it with arbitrary GPIO writes.

Stop immediately for unexpected heat, smell, supply collapse or abnormal LED
brightness. Backlight alone does not demonstrate DSI compatibility.

## Rollback

```sh
sh auo620-test.sh off
sh auo620-test.sh restore-driver
```

On the new image this restores the driver only until reboot. To restore the
entire firmware, write the preserved original SD image again. No persistent
module file is modified by the wrapper. Restoring MIPI alone does not roll back a
separately updated VPSS module.

## Building and flashing

Run from the workspace after cross-compiling the program and module with the
matching kernel release. Use the existing Ubuntu 22.04 build container; the
packager selects SDK host e2fsprogs 1.47.0 and its matching libraries. Older host
e2fsprogs 1.45.5 cannot safely modify this rootfs (unsupported FEATURE_C12).

```sh
docker run --rm --pull never --user "$(id -u):$(id -g)" \
  --volume "$PWD:$PWD" --workdir "$PWD" \
  --env PAGER=cat --env DEBUGFS_PAGER=cat --entrypoint /bin/bash \
  licheervnano-build-ubuntu:22.04 \
  LicheeRV-Nano-sdk/licheervnano-dev-log/package-auo620-test.sh \
  LicheeRV-Nano-sdk/install/soc_sg2002_licheervnano_sd/images/2026-11-08-06-23-a84002.img
```

The packager checks manufacturer data, module vermagic, embedded file readback,
ext4 integrity and unchanged partition geometry. With `GC2093_CAMERA_TEST=1`,
it also injects and reads back the rebuilt SDK `rawimages/boot.sd` and `fip.bin`, so rebuild
U-Boot and the kernel first; the camera build must retain
`KCFLAGS=-DGC2093_EXTERNAL_CLOCK`. Screen-only packaging preserves boot bytes.
The FAT filename remains `boot.sd`, but its contents must be raw FIT starting
with `d00dfeed`. The SDK top-level `boot.sd` contains a 128-byte CIMG flashing
container header and must never be used as the SD boot file.
SHA256SUMS covers the image
and transfer package. Verify it in the generated directory with `sha256sum -c SHA256SUMS`.

Prefer a spare SD card and retain a backup. Identify the card with
`lsblk -o NAME,SIZE,MODEL,TRAN,MOUNTPOINTS` and unmount its partitions. Replace
`/dev/sdX` below with the confirmed WHOLE card, not a partition. This destroys
data on that device. No card device is selected or written by the packager.

```sh
sudo dd if=auo620-2lane-test.img of=/dev/sdX bs=4M conv=fsync status=progress
sudo cmp -n "$(stat -c %s auo620-2lane-test.img)" auo620-2lane-test.img /dev/sdX
sync
```

Remove power before inserting the SD card or connecting the screen. First boot
with the screen disconnected to confirm SSH and kernel/module loading, then
power off and connect the verified cable. Run the tests manually after reboot.
# AUO 6.2-inch HX8394-F two-lane validation

## Status and limits

This is an experimental bring-up package, not a validated panel driver.
The module and static RISC-V executable have been cross-compiled. The 18-command
table has been checked against the supplied manufacturer script. Physical panel
communication, video output, backlight current and long-term stability remain
unverified. Target execution under host QEMU was not successful (illegal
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
The boot components, partition geometry, RNDIS settings and init scripts are
preserved. Only the MIPI module is replaced and `/opt/auo620-test` is added.
There is no new automatic panel initialization or test on boot. The original
module is retained in the test directory. Existing boot/display behavior is
otherwise unchanged; stop any application or boot splash using VO before testing.

`auo620-test.tar.gz` can instead be copied to the matching existing firmware.
It contains the program, matching test module, original module, wrapper and this
document. The kernel must be `5.10.4-tag-`. Never use force-load options.

Example transfer (RNDIS address from the existing image; confirm it is reachable):

```sh
scp auo620-test.tar.gz root@192.168.2.9:/root/
ssh root@192.168.2.9
cd /root
tar -xzf auo620-test.tar.gz
cd auo620-test
sh auo620-test.sh install-driver --hardware-checked
```

Module installation here is temporary. It does not overwrite the original
firmware's module file. If unloading fails, stop the display owner first; do not
force unload. A reboot of the old image restores its original module.

## On-board tests

For the new test image:

```sh
ssh root@192.168.2.9
cd /opt/auo620-test
uname -r
sh auo620-test.sh probe --hardware-checked
```

`probe` turns backlight off, configures the host and resets the panel, then reads
three bytes using DCS 0x04 with BTA. It does not send the manufacturer initialization
or start video. All-zero/all-FF replies are treated as inconclusive failures.
Any other reply verifies a response only, not the exact module or two-lane video.
On failure, inspect power, reset, D0 mapping and BTA; do not sweep voltages or
power/Gamma registers. BTA failure alone cannot prove the panel is damaged.

Only after the hardware checks and communication investigation:

```sh
sh auo620-test.sh bars --hardware-checked 10
sh auo620-test.sh red --hardware-checked 10
sh auo620-test.sh green --hardware-checked 10
sh auo620-test.sh blue --hardware-checked 10
sh auo620-test.sh black --hardware-checked 10
sh auo620-test.sh off --hardware-checked
```

Duration is 1..600 seconds, default 30. SIGINT/SIGTERM during the pattern loop
request cleanup. The test uses VO hardware patterns, not a camera, framebuffer
or image file. Successful return means API calls completed; only visual
inspection can confirm that the panel displayed the intended pattern.
The test turns off backlight, sends display-off/sleep-in, waits, and stops video.
Forced termination, kernel faults or power loss cannot guarantee cleanup.

Record ID bytes, `uname -a`, `/proc/modules`, `dmesg`, the exact command and exit
code, plus photos/video of each pattern. Inspect `/sys/class/misc/mipi-tx/device/backlight_gpio`.
If that interface is absent or unavailable, check module loading, device-tree
GPIOs and a running boot splash; do not bypass it with arbitrary GPIO writes.

Stop immediately for unexpected heat, smell, supply collapse or abnormal LED
brightness. Backlight alone does not demonstrate DSI compatibility.

## Rollback

```sh
sh auo620-test.sh off --hardware-checked
sh auo620-test.sh restore-driver --hardware-checked
```

On the new image this restores the driver only until reboot. To restore the
entire firmware, write the preserved original SD image again. No persistent
module file is modified by the wrapper.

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
ext4 integrity and unchanged boot/partition bytes. SHA256SUMS covers the image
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
AUO620 / GC2093 integrated image validation, 2026-11-22

Image:
  install/soc_sg2002_licheervnano_sd/images/2026-11-22-auo620-gc2093-validated.img
  Bytes: 1694499328
  SHA256: 27373ee41d13d0777f07f219f1f35974ce85b8691420f1313627a78529df156c
  Compatible base: 2026-11-08-06-23-a84002.img
  Generated packages and audit:
    install/soc_sg2002_licheervnano_sd/development/auo620-gc2093-validated-20261122/
    SHA256SUMS, image-audit.json, auo620-test.tar.gz, gc2093-test.tar.gz
  Built from the screen changes following 3902c3e69; committed after acceptance.
  Images, transfer packages, public keys and test media are not tracked in Git.

Build:
  Existing Ubuntu 22.04 build container, host UID/GID.
  U-Boot rebuilt with KCFLAGS=-DGC2093_EXTERNAL_CLOCK.
  Linux kernel, device tree and boot.sd rebuilt.
  Both compiled device trees use pwm-gpio = <0x07 0x02 0x00>:
    Nano porte bank, pin 2, GPIO_ACTIVE_HIGH.
  Rebuilt Linux DT bytes verified present in boot.sd:
    515fa7271fe73400aa6e577dfb957b60d127b4c27992112f0012f7d5ba949542
  VPSS rebuilt against kernel using base/sys Module.symvers.
  VO/MIPI rebuilt using base/sys/VPSS Module.symvers.
  Static RISC-V sample_dsi rebuilt.
  Final module build passed without unresolved-symbol warnings.
  Container lacked FFmpeg/Node test tools; existing host binaries/libraries
  were used through read-only mounts, without installing tools on the host.
  A mistaken missing Node bind source created an empty /usr/bin/node directory;
  the user removed it with sudo rmdir and its absence was verified.

Host/package validation:
  Manufacturer initialization table checked: 18 commands.
  Two native C driver regressions passed: custom black and BTA timeout.
  RAW/ISP, recording/control and hardware JPEG mocked regressions passed.
  All 34 Web/package tests passed without skips, including:
    Real MP4 decoding, offline HTTP, concurrent startup/poll,
    public-key ownership/modes, UTC+8 and rebuilt boot payload replacement.
  Shell syntax and git diff --check passed.
  Packaged file readback, module vermagic and static RISC-V ELF checks passed.
  Rebuilt boot.sd/FIP and USB boot markers matched SDK source artifacts.
  Rootfs e2fsck -fn passed; partition geometry and image size unchanged.
  Asia/Shanghai timezone, SSH 0700/0600/root ownership and public keys verified.
  RISC-V Python/FFmpeg/NTP/SSH dependency closure: 30 programs/libraries.
  All generated SHA256SUMS entries passed.
  All 31 audited application/config/module files and 30 runtime files
  matched board SHA256 exactly after deployment (61 total).

Board validation:
  Hardware wiring/power unchanged, explicitly confirmed by the user.
  User approved a brief camera-service pause for exact image-driver loading.
  Only MIPI/VO/VPSS reloaded; no reboot, force-unload or sensor-clock/reset change.
  Existing manual exposure/gains and sharpen/presharpen/YNR settings restored.
  Image-matched modules persisted in /mnt/system/ko and /opt/auo620-test:
    soph_vpss.ko:
      cb3056b4b5eaaa0590f8c55e58f0a4030e52a90574cabe567f230d8f29c1949c
    soph_mipi_tx.ko:
      9874d10d53d7166b2bbb990cf82b682b272d0d8831547af17f48eede6ade11dc
    sample_dsi:
      17ded75cd628e995f38d025ead3534e9ec788e3b3c50342b881c7353dd464240
  Bars 30 seconds; red/green/blue 15 seconds each; black 45 seconds.
  All commands exited 0; user visually confirmed complete bars, RGB/black
  and backlight shutdown. Final logical backlight readback: 0.
  Simultaneous camera recording and JPEG:
    MP4: 142 frames, 29.991143 fps, no warning, complete decode passed.
    JPEG: 0.369399 seconds total, 0.134079 seconds capture, decode passed.
    Test MP4/JPEG deleted through the API; no media backups retained.
  Final capture status: connected/online, 4977 frames, 29.991275 fps, gaps 0.
  external_sensor_clock=Y and skip_sensor_reset=Y retained.
  No screen test or media-validation helper left running.

Limits:
  No SD card write this task; rebuilt kernel/FIP have not been cold-booted
  from the new image. Live verification used the running compatible kernel
  and the exact image-matched application/config/module/runtime payloads.
  Panel ID/BTA still times out; no verified panel ID or model identification.
  Screen test remains manual and does not display camera frames on the LCD.
  Touch, optical refresh rate, backlight current and long-term stability untested.

CORRECTION after user cold-boot attempt, 2026-11-22 20:20:
  Do not flash the above validated.img again: its SD boot.sd was incorrectly
  copied from the SDK CIMG flashing-container output rather than rawimages/boot.sd.
  Working offline image boot.sd starts with FIT d00dfeed at byte 0.
  The failed image starts with CIMG 43494d47; FIT starts at byte 128.
  U-Boot loads FAT boot.sd and passes its beginning directly to bootm.
  Previous source/hash checks passed despite this format error; they did not
  establish cold-boot success. The live tests used the older running kernel.
  The packager now selects rawimages/boot.sd and checks the raw FIT header before
  injection. Its regression exercises both SDK artifacts and rejects CIMG input.

Corrected image:
  2026-11-22-auo620-gc2093-bootfix.img
  SHA256: 9a28eea4c05453cf053012dec1cd48b3c0d359e9a2f9d963fbe55d2dba42e3ab
  All 34 regressions and corrected image audit passed.
  User independently flashed and powered on; reports camera working.
  SSH confirms rebuilt kernel #7 PREEMPT Sun Nov 22 10:31:53 UTC 2026.
  Live camera: online, 12967 frames, 29.996616 fps, gaps 0, no recording.
  external_sensor_clock=Y and skip_sensor_reset=Y.
  This confirms corrected-image cold boot and camera service, not a full
  post-flash card readback. Screen tools are present; MIPI test driver is not
  auto-loaded. New cold-boot screen visual testing remains manual/pending.

Official benchmark combined image, 2026-11-22:
  2026-11-22-auo620-gc2093-lvgl-benchmark.img
  SHA256: e59cd7c6cbe7e79be4540186ecd15dc9f28a70fd18f13a362878d516cfe900e8
  Size: 1694499328 bytes.
  Default payload: AUO620 screen tests, GC2093 camera/Web demo,
  and the unmodified official LVGL 8.3.11 lv_demo_benchmark with assets/fonts.
  Preserves tested RGB888 VO/MIPI adapter, private VB pool, display lock,
  active-high backlight handling and Ctrl-C cleanup. No display demo autostart.
  Includes VO per-file context fix and pattern-layer mask cleanup fix.
  Camera and AUO620 MIPI drivers load at boot; PWM does not reclaim backlight.
  Board/SDK comparison: 33 persistent files matched before benchmark replacement.
  Official benchmark: all scenes completed and Weighted FPS summary generated
  by accelerated native regression; 4 LVGL tests, 3 startup tests,
  4 native display-driver tests and 34 Web/packaging tests passed.
  Image audit: 35 application/config/module/license matches and 30 runtime
  dependency files verified, including static official benchmark entry point.
  Original FIT boot.sd and rebuilt FIP matched SDK exactly; CIMG rejected.
  Partition geometry, ext4, UTC+8, SSH key permissions and default apps passed.
  No SD write, reboot or official-benchmark optical validation in this task.
  New image boot, screen and camera acceptance are for the user after flashing.

Benchmark timing correction:
  The previous image's benchmark FPS values are invalid: lv_tick_inc ran only
  outside lv_timer_handler, so each refresh measured zero elapsed milliseconds.
  Upstream's zero-time fallback produced 9000/10000/11000 and weighted 8869 FPS.
  lv_port_tick.c/.h now supply CLOCK_MONOTONIC directly through LV_TICK_CUSTOM;
  the timer advances during rendering and synchronous display flush.
  5 LVGL regressions passed, including real elapsed time inside a delayed flush.
  The accelerated full-scene test verifies resources/report generation only.
  Board short test: 97 submitted frames in 10 seconds, clean exit.
  Corrected full board run: Weighted FPS 8, scene results 4..12 FPS,
  opacity speed 100%, 852 submitted frames; result CSV collected.
  Camera remained online at 29.991475 FPS with gaps 0 and no recording.
  Display exited cleanly, backlight 0; no camera restart or parameter changes.
  Corrected image: 2026-11-22-auo620-gc2093-lvgl-benchmark-tickfix.img
  SHA256: fead4b49ea0d81a429a713325efbee92c95dbc4a208b088fb60dd380db3e5c3c
  Only the LVGL executable was replaced; MBR/FAT/FIT/FIP and other applications
  are preserved. ext4 and executable readback passed; no SD write or reboot.

Final combined image with standalone VB lifecycle fix, 2026-11-22:
  2026-11-22-auo620-gc2093-lvgl-final.img
  Size: 1694499328 bytes.
  SHA256: a4617fbf7f786d3ece60ae96e2f47d9db83ab7eb7fe52f126e02e9b8e2496ff0
  LVGL now owns a paired CVI_VB_Init/Exit reference. Stopping the camera no
  longer leaves LVGL unable to create its private display pool. Global VB
  configuration is not changed; other processes retain their own references.
  LVGL executable:
    6b8564766b89df51cb3da7a4ef1f00ef012116c51302feb2333521ebb3604331
  Incrementally rebuilt from tickfix.img with the new static RISC-V executable.
  Exact boot-area preservation, rootfs image readback, executable readback
  and e2fsck -fn before/after replacement passed. No boot format change.
  6 LVGL regressions, 4 native driver tests and 3 startup tests passed.
  New VB regression covers standalone/shared references, initialization failure
  and pool creation failure cleanup.
  Board/SDK comparison: 35 payload and 30 runtime files matched exactly.
  Standalone full official benchmark: Weighted FPS 19, opacity speed 100%,
  1675 submitted frames; results completed before the 130-second clean exit.
  Camera-parallel full benchmark: Weighted FPS 8, opacity speed 87%,
  767 submitted frames; results completed before the 130-second clean exit.
  Bars immediately after LVGL passed for 5 seconds standalone and 3 seconds
  with the camera active. Backlight readback 0 and display lock released.
  This run checks command completion and cleanup, not new optical acceptance.
  Simultaneous recording and hardware JPEG:
    MP4: 143 frames, 29.991474 FPS, no warning; complete decode passed.
    JPEG: 0.192815 seconds total, 0.088989 seconds capture; decode passed.
  Camera after media decoding: online, 6687 frames, 29.991533 FPS, gaps 0.
  Test media deleted through the API, temporary board helper removed.
  external_sensor_clock=Y and skip_sensor_reset=Y unchanged.
  Camera restored to its original stopped state; no display helper left active.
  Full image audit report:
    install/soc_sg2002_licheervnano_sd/development/lvgl-final-image-audit.json
  Final image preserves driver and camera-service autostart; screen tests and
  LVGL remain manual. No SD flashing, reboot or new-image cold-boot acceptance.
  The user must verify final-image startup after independently flashing it.

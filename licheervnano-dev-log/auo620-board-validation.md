AUO620 board validation, 2026-11-22
Kernel: 5.10.4-tag-, RISC-V
Hardware connection/power safety confirmation: explicitly accepted by user.

Initial failure: soph_mipi_tx not loaded.
After loading: boot timing kept smooth mode active; backlight GPIO returned ENODEV.
Explicit test takeover now stops boot display timing and acquires panel GPIOs.
Nano schematic: PWR_GPIO2 -> BL_PWM -> AW9962 CTRL, active high.
Boot S04backlight configures PWM10 at 100 kHz, 50% duty.
GPIO writes cannot control the pad while pinmux selects PWM10.
Validated automatic takeover: mux 0x00000004 -> 0x00000000, logical backlight 0.
Only the Nano backlight mux is changed after validating DT GPIO controller/pin.

Initial ID "08 0f 5f" was not trustworthy: BTA error returned success and
the driver copied an uninitialized allocation. MIPI now zeroes the buffer,
and VPSS returns -ETIMEDOUT for BTA failure. ID detection remains unverified.

User confirmed complete normal color bars.
First pure-color cycle: user observed red, green, blue, WHITE instead of black,
then confirmed backlight off. All commands returned 0, illustrating why visual
confirmation is required.
Root cause: custom pattern color did not update pattern intensity registers.
VPSS fix clears/sets the actual pattern RGB registers.
User allowed a brief camera-service pause to reload shared VPSS; no board reboot.
After fix: user confirmed BLACK normal. Graceful SIGTERM cleanup returned 0;
logical backlight 0. Camera recovered online, about 29.99 fps, gaps 0.
Sensor external_sensor_clock=Y and skip_sensor_reset=Y were retained.

Matching module builds succeeded, vermagic=5.10.4-tag- preempt mod_unload riscv.
Static screen executable: ELF64 RISC-V, no interpreter.
Two native driver regressions passed: custom black after full-intensity pattern,
and BTA timeout not returning success or consuming stale received data.
Manufacturer initialization check: unchanged 18-command approved candidate.
Two directly affected image-packaging regressions passed.

Persistent VPSS SHA256: c00fab348ddd496117c6df4ab93f72da15bd5f0171644dda6a29725fc33e5d14
Persistent MIPI SHA256: 7ebe4cde66cd6e944df1c1ba6fad94aea4695e06ace3f59992d0ca53a321fb7b
Static tester SHA256: 17ded75cd628e995f38d025ead3534e9ec788e3b3c50342b881c7353dd464240
Old files retained locally for rollback; no photos/videos backed up.
Current SD image was not regenerated. Touch, brightness calibration,
backlight current and long-duration stability were not tested.

The above records the initial bring-up before the subsequent rebuild.
Later image-matched module hashes and acceptance results are recorded in
auo620-gc2093-image-validation.md.

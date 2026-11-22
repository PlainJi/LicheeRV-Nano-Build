# DECXIN GC2093 hardware ISP capture and recording

## Verified board behavior

Hardware ISP -> VPSS -> H.264 recording now works on the connected board.
The 60-second recording contains 1801 decoded 1920x1080 frames, with measured
PTS/delivery rate approximately 29.99 fps and no adjacent timestamp gaps exceeding 50 ms.
The earlier 10-second recording contains 301 frames at approximately 29.99 fps.
The original streams and the final teardown-fixed 60-second stream pass
FFmpeg decoding without errors, and FFprobe reports
30/1 fps. The frame counts include the initial frame and the frame at the
duration boundary. Ten consecutive two-second recordings and a further 60-second recording pass,
with ION usage returning to zero after each run (peak 42835968 bytes).
SIGTERM preserves 139 encoded frames in a real board test and also releases ION.
This verifies short, repeated captures, not hours of recording or every SD card.

The all-online `VI_ONLINE_VPSS_ONLINE` experiment stalled inside ISP, leaving
VPSS work buffers incomplete and GetChnFrame returning 0xc006800e.
The working configuration is `VI_OFFLINE_VPSS_ONLINE`: hardware ISP uses an
intermediate memory buffer, then feeds VPSS online. "Offline" does not mean
CPU demosaicing. The normal SDK NR buffer allocation is restored, and GC2093's
ISP frame-rate mapping is corrected from the fallback 25 fps to 30 fps.
VENC uses the SDK asynchronous stream queue and separate send/get operation;
VPSS must be bound before StartRecvFrame, otherwise the input queue fills
without producing encoded output in this SDK.

The original online-VPSS teardown skipped VI_DisableChn, leaking VI_DMA_BUF
on each process exit. Repeated tests exhausted ION and exposed a driver Oops
during initialization failure. The fixed camera teardown explicitly stops VI
and frees its DMA allocation before destroying VPSS and exiting SYS/VB.
Initialization failures use the same ordered cleanup instead of exiting SYS
while VPSS is still active. The board was rebooted with permission to clear
the old leaked buffers and Oops before the above repeat tests.

Hardware ISP photography also saves a complete 1920x1080 RGB PPM showing a real
scene. Software RAW preview remains available and the RAW12 capture
(3110400 bytes) was rechecked after the pipeline changes.
Noise and color/exposure quality still need GC2093-specific ISP tuning;
the current default algorithms are not calibrated for this module.

The original image missed the actual S00kmod and S02config startup paths.
S00kmod loaded CIF without protection parameters; S02config changed pin 18 back
to MCLK1. The corrected startup scripts use `/etc/gc2093-photo.ini` as a marker,
load CIF with both protections enabled, and leave pin 18 as GPIO input.
After reboot, both module parameters read Y, pinmux reads 3 and GPIO direction
remains input. A no-P/N-swap test decoded RAW10 without ECC/CRC errors and
received frames. The verified configuration therefore uses no P/N swaps.

The earlier photo-test and RAW-preview images do not contain the hardware
recording changes. The current board's `/opt/gc2093-test` program and scripts
are updated persistently; the SDK packager includes the new video wrapper.
No SD card was flashed for this update.

## Experimental hardware assumptions

This image targets DECXIN-3467V1 GC2093 with its onboard 24 MHz oscillator,
connected to the Nano 70415/70418 CSI interface with a correctly oriented cable.
Pin 18 is treated as RESET, but the host does not drive its level. The module
must bring itself out of reset through its own default circuitry. If it cannot,
this experiment will fail; software cannot compensate without changing the
agreed RESET policy. Register initialization still performs software reset.

Before connecting, confirm pin order/contact orientation, 3.3 V input on pin 22,
ground continuity, and 1.8 V-compatible I2C/RESET circuitry. Disconnect every
power source before inserting or removing the camera. Do not connect this module
while booting an old image that may route MCLK onto pin 18.

The test U-Boot is built with `KCFLAGS=-DGC2093_EXTERNAL_CLOCK`. It changes
PAD_MIPIRX0N/XGPIOC10 (camera pin 18) from MCLK1 to GPIO input, without driving
the RESET voltage. The CIF module is loaded with
`external_sensor_clock=1 skip_sensor_reset=1`; sensor clock programming and
sensor RESET GPIO calls are bypassed. Both parameters are read-only after load.
These options apply to all sensors in this experimental image, so other camera
modules needing host MCLK/RESET are not supported by this configuration.

No camera application is added to startup. The previous AUO620 screen test
programs remain available, but screen/camera simultaneous operation is untested.

## Sensor configuration

- Non-WDR, 1920x1080 RAW10, two data lanes, nominal 30 fps.
- I2C bus 4, seven-bit address 0x37 (decimal 55 in this SDK's INI).
- Receiver lane order CLK/D0/D1 = 2/4/3; P/N swap = 0/0/0,
  verified on the connected module. With the old 1/1/1 settings no HS clock was
  detected. Confirm the actual board/cable before applying this to another module.
- No external MCLK, no hardware sync, no GPIO-based sensor switching.
- The driver checks registers 0x03f0/0x03f1 for chip ID 0x2093 before ISP startup.

The sensor test library is compiled with `GC2093_EXTERNAL_24M=1`. It uses
PLL register 0x03f8=0x30, line length 2628 and frame length 1218, following the
explicit 24 MHz linear mode in the K230 SDK. The remaining initialization and
ISP/AE/AWB code come from this SDK; the above frame-rate tests cover the
connected module only, with image quality and long-term stability unverified.
This is not a complete
port of the K230 register table or a manufacturer-certified DECXIN driver.

Reference:
https://github.com/kendryte/k230_sdk/blob/main/src/big/mpp/kernel/sensor/src/gc2093.c
(`gc2093_mipi2lane_1080p_30fps_mclk_24m_linear`).

## Manual capture

After flashing and booting the camera test image:

```sh
ssh root@192.168.2.9
cd /opt/gc2093-test
sh gc2093-photo.sh --hardware-checked --software-raw /mnt/data/test-004.ppm
sh gc2093-photo.sh --hardware-checked --software-raw /mnt/data/test-005.ppm
sh gc2093-photo.sh --hardware-checked /mnt/data/isp-photo.ppm
```

Omit the output argument to use a timestamped name in `/mnt/data`.
The directory must already exist and be writable. Existing files are not
overwritten. Software preview captures one RAW frame, stops the SDK pipeline,
then converts it on the board. It uses a fixed reference exposure of half the
current frame length and restores the original exposure afterward. A RAW
warm-up loop is not used: repeated dump calls failed in this SDK configuration.
Stop other camera/ISP users first. This is not a screen preview, video recording
or network stream.

Omitting `--software-raw` uses the verified hardware ISP path. It prints live
CSI/VI/VPSS diagnostics on frame timeout and uses a 10-second first-frame
timeout. It selects a GC2093 tuning file path instead of incorrectly importing
the default GC4653 tuning file.

The output is a standard binary RGB PPM (P6), approximately 6.2 MB per image.
Software preview unpacks RAW12 pairs, uses OpenCV RGGB demosaicing, and applies
an approximate black level of 256 and gamma 2.2 through a small lookup table to
limit memory usage. These display settings are not a calibrated ISP pipeline.
The hardware ISP saver supports planar YUV420/NV21 strides and BT.601 conversion.
Copy photos to the computer from a separate host terminal:

```sh
scp root@192.168.2.9:/mnt/data/test-004.ppm .
```

PPM opens in many image viewers; JPEG conversion can be done on the computer,
for example `ffmpeg -i test-001.ppm test-001.jpg` if FFmpeg is installed.
No JPEG encoder is required on the board for this first test.

## Hardware video recording

Run manually on the board; nothing is added to startup:

```sh
cd /opt/gc2093-test
sh gc2093-video.sh --hardware-checked /mnt/data/video-001.h264 60
```

The output is a video-only H.264 elementary stream, 1920x1080, nominal 30 fps,
CBR target 8192 kbit/s, with no OpenCV conversion or raw-frame copies to the CPU.
VENC is bound directly to VPSS; the CPU writes only compressed packets to SD.
The final summary reports frame count, bytes, measured timestamp/delivery fps,
and timestamp gaps. It warns explicitly if full 30 fps is not achieved.
Default duration is 60 seconds, with a supported range of 1..3600 seconds.
Allow approximately 65 MB per minute plus free-space margin.
The shared photo/video lock rejects simultaneous instances. Existing files are
never overwritten. Ctrl-C/SIGTERM finalizes and preserves the frames already
written; runtime/SD errors remove the failed recording. Power loss/SIGKILL
cannot guarantee finalization. This manual mode does not provide a preview.
Browser preview is available through the separate Web service below.
Audio, live LCD output and saved-file MP4 muxing are not implemented.

Copy to the host and remux without re-encoding:

```sh
scp root@192.168.2.9:/mnt/data/video-001.h264 .
ffmpeg -framerate 30 -i video-001.h264 -c copy video-001.mp4
ffprobe -v error -count_frames -select_streams v:0 \
  -show_entries stream=codec_name,width,height,r_frame_rate,nb_read_frames video-001.h264
ffmpeg -v error -i video-001.h264 -f null -
```

Validated recordings are on the board at
`/mnt/data/isp-video-10s-20261115.h264` and
`/mnt/data/isp-video-60s-20261115.h264`. The final teardown-fixed recording is
`/mnt/data/isp-fixed-60s-20261115.h264`.

## ISP noise diagnostics and reversible comparisons

The optional fourth wrapper argument selects a diagnostic/comparison mode:

```sh
sh gc2093-video.sh --hardware-checked /mnt/data/ae-check.h264 10 diagnostic
sh gc2093-video.sh --hardware-checked /mnt/data/sharpen-off.h264 10 no-sharpen
sh gc2093-video.sh --hardware-checked /mnt/data/manual-reference.h264 10 low-gain
```

`diagnostic` only reports ISP settings and actual exposure/gains once per
30 encoded frames. `no-sharpen` disables both sharpening stages, leaving AE
unchanged. `low-gain` is a fixed manual reference: 33000 us exposure, 4x sensor
gain, and 1x digital/ISP gain. It is NOT an automatic gain limit or a general
image-quality preset: dark scenes can become too dark and bright scenes can
clip. Modified settings are saved and restored before ISP shutdown, including
partial-application failures and normal signal cleanup. Omitting this argument
preserves the default recording behavior and does not add ISP diagnostic calls.

### Live adjustment while recording

Start a controlled recording in the first board SSH terminal:

```sh
cd /opt/gc2093-test
sh gc2093-video.sh --hardware-checked /mnt/data/manual-test-001.h264 120 control
```

In a second root SSH terminal on the same board:

```sh
cd /opt/gc2093-test
sh gc2093-ctl.sh status
sh gc2093-ctl.sh manual 10000 4096 1024 1024
sh gc2093-ctl.sh sharpen 0
sh gc2093-ctl.sh presharpen 0
sh gc2093-ctl.sh ynr 16
sleep 1
sh gc2093-ctl.sh status
sh gc2093-ctl.sh auto
sh gc2093-ctl.sh reset
```

`manual US AGAIN DGAIN ISPDGAIN` sets exposure in microseconds and all three
gains together, disabling AE. Gains use integer SDK units: 1024=1x, 2048=2x,
4096=4x. The example requests 10 ms and 4x sensor gain with 1x digital gains.
Allowed ranges are US 10..33000, AGAIN 1024..74976, DGAIN 1024..10240 and
ISPDGAIN 1024..32767. Quantization means actual exposure/gain may differ;
`status` separates the requested values from AE-reported actual values.
Prefer keeping digital gains at 1024 initially. Manual brightness does not
adapt to illumination. `auto` restores AE operation with fixed-frame-rate mode
and a 33 ms exposure ceiling, without resetting sharpening or YNR.

`sharpen N` and `presharpen N` accept 0..255; zero disables that stage, positive
values enable it and set GlobalGain in both the manual field and every ISO
table entry, preserving other sharpening parameters. The original defaults
are 32. `ynr N` sets the luminance NoiseSuppressStr field across all ISOs
(0..255) and enables YNR, leaving other YNR settings untouched. Zero here is
a strength value, not a whole-module bypass. Try small changes; higher
strength is not a calibrated quality preset and may sacrifice detail.
BNR/TNR/CNR, white balance and sensor registers are not exposed by this control.

`reset` restores the complete exposure, sharpen, presharpen and YNR snapshot
from the start of this recording, including the original automatic ISO tables.
Normal exit/Ctrl-C/SIGTERM restores the same snapshot. Nothing is written to
the tuning bin or retained as a new default for the next recording.
Settings settle over several frames; an `OK accepted` confirms the SDK accepted
the update, not that the immediately following frame already uses it.

Control uses a root-only local UNIX datagram socket at
`/run/gc2093-control.sock`, with one acknowledged command processed per encoded
frame. There is no network listener, live preview or extra camera process.
Invalid commands return nonzero without stopping recording. SDK update errors
attempt rollback; rollback/reset failure stops the recording as an explicit
error. A two-second client timeout means outcome unknown: query status rather
than assuming success. Without a `control` recording, commands fail explicitly.
Do not delete an active socket. After SIGKILL/power loss cleanup is not
guaranteed; if a stale socket remains, confirm no camera process is running
before removing that exact path. A normal stop removes it automatically.

The board live-adjustment test recorded 601 frames in 20 seconds at 29.991 PTS
fps (29.972 delivery fps), without timestamp gaps over 50 ms, and passed full
H.264 decoding. Requested 8000 us/2048 gain measured 7991 us/2031; requested
12000 us/4096/2048/1536 measured 11986 us/4092/2048/1536. Sharpening disable,
YNR 16, auto and reset were read back successfully. Out-of-range exposure and
sharpen commands were rejected while recording continued. ION returned to
zero and the socket disappeared after completion. This verifies controls and
short-run frame rate, not the image quality of arbitrary chosen values.
The deployed-version SIGTERM test preserved 120 frames at 29.993 PTS fps,
with requested sharpen/presharpen/YNR values 12/8/8 read back before stopping.
The subsequent three-second diagnostic recording returned to automatic AE,
sharpen/presharpen 32 and YNR strength zero, producing 91 frames at 29.991 fps.
Both stops released ION and removed the control socket.

### Noise measurements

The initial noisy-scene measurement was approximately 33114 us, ISO 3900,
and 38..39x sensor gain (gain units are 1024 per 1x), with digital/ISP gain
approximately 1x. Exposure is already close to the 30 fps frame budget;
extending shutter time is not a full-frame-rate remedy. The GC2093 tuning bin
is absent. SDK defaults enable BNR/TNR/YNR/CNR, but the automatic YNR
NoiseSuppressStr endpoints are zero, while sharpen and presharpen gains are
32 with noise suppression disabled. Enabled modules are not proof of adequate
module-specific tuning.

The first comparisons changed viewpoint/illumination and are not a controlled
sharpening comparison. After the camera and lighting were fixed, default and
no-sharpen eight-second recordings each produced 241 frames at 29.991 fps,
with no timestamp gaps over 50 ms; every run returned ION usage to zero and
passed full FFmpeg decoding. Both used ISO 100 and 1x gain, with settled
exposure approximately 8.0..8.2 ms. Disabling sharpening visibly reduced fine
grain, at the cost of softer detail. In the same flat 128x128 region at
(240,420), frames 90..119 had mean decoded grayscale 222.83 vs 223.31 and
mean-centered inter-frame RMS 1.23 vs 0.74 gray levels. This is a local
compressed-video comparison, not a RAW sensor SNR or calibrated noise score.
The fixed 4x/33 ms reference clipped this brighter scene (AE average luma 245,
the measured region 255); its low variation is not noise reduction evidence.

These measurements support high gain plus default sharpening as contributors,
but do not establish hardware failure or complete low-light tuning. Focus,
color, temporal ghosting and fine-detail retention remain uncalibrated.
Do not substitute another sensor's tuning bin or claim the bright-scene
comparison validates the earlier high-gain scene.

The live-control executable, video wrapper and control client wrapper are deployed under
`/opt/gc2093-test`; their SHA256 matches the host build/scripts. The previous
diagnostic-only versions remain as `gc2093-photo.pre-live-20261115` and
`gc2093-video.sh.pre-live-20261115`; the older pre-quality backups are also
preserved. The earlier deployed default and no-sharpen
three-second recordings each contain 91 frames at 29.991 PTS fps, pass complete
decoding and return ION to zero. Host video/photo tests, shell syntax checks,
cross-compilation and whitespace checks pass. No SD image was flashed.

For deterministic frame extraction from elementary H.264, decode by frame
number instead of relying on input-side seeking, and verify the PNG exists:

```sh
ffmpeg -v error -i sharpen-off.h264 -vf 'select=eq(n\,120)' \
  -frames:v 1 sharpen-off.png
test -s sharpen-off.png
```

## Browser preview, ISP controls, recording and photos

Run on the board as root after stopping other camera applications:

```sh
cd /opt/gc2093-test
python3 -u gc2093-web.py
```

Open the complete access URL printed at startup, for example
`http://192.168.2.9:8080/?token=...`. The random access token changes on every
start; the browser exchanges it for an HttpOnly/SameSite cookie and redirects
to `/`. The page supports H.264 live preview, automatic/manual exposure,
three gains, sharpen/presharpen/YNR, reset, start/stop recording, JPEG capture,
status and media downloads. Stop the foreground service with Ctrl-C, or send
SIGTERM to its printed PID. This direct entry retains token authentication.
Camera test packages now also contain an opt-in installation of the board's
boot-time entry, described below.

### Board changes integrated into the SDK (2026-11-22)

The latest non-media files from the verified board-difference backup were
integrated without replacing this newer validation record with the board's
older README. Native camera/driver binaries and the sensor INI were identical
to local build inputs. NTP configuration, startup and UTC timezone were also
identical, so no duplicate time configuration was added. The two captured
`udhcpd.usb*.conf` files are runtime outputs, not authoritative source files;
the existing `S30gadget_nic` remains responsible for generating them.

`S31rndis_internet` retains gateway `192.168.2.100` and now uses that host as
DNS, matching the board. This requires a DNS service on the host; the SDK does
not configure host DNS forwarding or NAT.

`gc2093-web-start` listens on `0.0.0.0:8080` without waiting for NCM.
Home `192.168.2.9:8080` and company `10.253.38.1:8080` work directly, allowing forwarded
Host `10.20.60.73:8080`. It explicitly passes `--no-auth`, preserving the user's
trusted-network setup. Direct Python startup remains authenticated unless
that switch is supplied. Unknown Host headers, foreign origins and missing
control headers are still rejected, including in the no-auth mode.
No-auth is not suitable for untrusted networks.
With a wildcard listener, a direct Host must exactly match the connection's
local destination IPv4 and service port. This supports interfaces configured
after startup without allowing arbitrary Host names or removing Origin checks.

HTTP starts before camera initialization. `/api/status` returns `connected`,
`state` (`starting`, `online`, `offline`), the diagnostic `error`, and a nullable
`isp`. A failed camera startup is logged and cleaned up without stopping HTTP.
The offline page displays a camera-unavailable message, disables ISP/photo/start
recording controls, and keeps existing file listing/download/deletion available.
Camera actions and preview return 503 rather than reporting false success.
After reconnecting the camera safely, restart the Web service; automatic hardware
reinitialization or live connector hot-plugging is not implemented.

For future images, pass `SSH_AUTHORIZED_KEYS_FILE=/path/to/authorized_keys` to
`package-auo620-test.sh`. This opt-in input accepts plain public keys only,
rejects private-key input, installs root-owned `/root/.ssh` (0700) and
`authorized_keys` (0600), and verifies exact readback. No personal keys belong
in the repository. When unset, the base image's SSH authorization is unchanged.
If packaging in Docker, explicitly mount only the public-key input read-only
and forward this variable; do not mount private keys.

The executable `S99gc2093-web` provides start/stop/restart/status, readiness
checks and graceful shutdown. It skips images without an installed runner.
The camera packaging path installs the runner with execute permission, the
init script and updated DNS/module loader, with injected-file readback checks.
Both module-loading paths only apply external-clock/reset-skip flags when
`/etc/gc2093-photo.ini` is present; unrelated sensor images keep their original
behavior. Boot-time pinmux still has to protect GC2093 RESET.

The browser now tears down MSE/event waits when hidden or leaving the page,
then resumes on visibility, focus, pageshow or a preview click. It does not
await an unresolved Chrome `play()` promise while feeding more fragments.
Intentional background cancellation does not report a capture failure.
Preview FFmpeg uses `skip_trailer` to avoid growing an end index for a stream
that is never intended to be seekable or finalized as a recording. Ordinary
saved MP4 finalization is unchanged.

All 31 host Web regressions pass, including pending-play frame feeding,
background cancellation/resume, authenticated/no-auth forwarded Host and
Origin checks, missing-runner skip and visible startup failure. JavaScript,
shell and packaging-script syntax checks pass. New checks cover HTTP during
initialization and after failure, offline media access and camera-action errors,
startup cleanup, wildcard destination Host checks, offline UI, and public-key
image injection/readback/modes. The SSH injection test uses a disposable ext4
filesystem; this repair does not rebuild or flash a complete image.

Board repair verification: both home and NCM-local URLs returned 200, the
camera remained online at 29.99 fps with zero gaps, and H.264 preview MP4
initialization was received. A separate `--program /bin/false` instance on
port 8081 proved HTTP survives startup failure without touching the connected
camera pipeline. Chrome verified the online MSE/control state and the offline
message/disabled camera controls. That instance and its temporary files were
removed afterward. SSH BatchMode login succeeds after installing the host's
public key. Previous ISP settings were restored, with no active recording or
media changes. The company's external TCP forwarding was not tested from home.
See `gc2093-web-repair.log`; the installed service is persistent, but no new
complete image was generated or flashed for this repair.

The Web process owns a single persistent hardware camera pipeline using
`--gc2093-service CONFIG.ini`. The native process sends bounded, framed H.264
access units over stdout (16-byte little-endian `GC29`, payload length, PTS
header); all SDK logs go to stderr. Python drains the stream separately from
SD writes and preview remuxing, with frame-count and byte-bounded queues.
This isolation is required: blocking hardware draining during SD fsync or
FFmpeg startup exhausted the SDK's short packet queue in initial tests.
There is no software demosaicing or continuous software video encoding.

The already-installed FFmpeg copies H.264 into per-frame fragmented MP4,
decoded by the browser's MediaSource API. Preview is 1920x1080/30fps, with at
most two concurrent preview clients. A bounded history (90 frames, at most
8 MiB) is retained only in RAM. New clients start at the latest IDR, not an
arbitrary P frame; MP4 tfhd/trun sync flags identify the bootstrap frame.
Slow clients disconnect and reconnect instead of accumulating an unbounded
queue. Recording start/stop
does not restart ISP or reset its parameters. A recording starts at the next
IDR, with SPS/PPS headers retained, and saves only when requested, not whenever
the Web service is running.

### Low-latency preview and measurement

The original preview waited for an entire one-second GOP before publishing
each MP4 fragment, and allowed seconds of browser buffering. The current
muxer uses `frag_every_frame`, a 256-byte raw-H.264 input packet size and a
fixed 90000 Hz track timebase. It still copies the hardware H.264 without
re-encoding. HTTP enables TCP_NODELAY. Browser MSE uses the actual segment
timestamps, targets approximately 70 ms behind its buffered live edge and
seeks forward if lag exceeds 200 ms, with slight rate correction for smaller
drift. This trades an occasional preview frame skip for freshness; it does
not skip recorded hardware frames. Do not enable FFmpeg input
`-avioflags direct` on this board: testing lost startup SPS/PPS and failed
codec probing.

The page displays an explicitly labeled software estimate:
SDK frame PTS -> browser expected presentation time. Per-frame MP4 output
is paired with the original hardware PTS in FIFO order (the encoder uses
normal P frames, no B frames). `/api/preview-clock` supplies a
decode-time/PTS anchor and board monotonic time. The browser estimates clock
offset using the lowest-RTT sample of the last ten requests, then maps
`requestVideoFrameCallback` media time/expectedDisplayTime back to that anchor.
Clock RTT and playback-buffer size remain in `window.previewTiming` for
diagnostics, not in the compact header. Missing/stale clock
data is reported, not replaced with a zero-latency claim.

Measured over the wired USB connection in real headless Chrome:

| Load | Samples | SDK PTS -> display estimate median / p95 / max |
| --- | --- | --- |
| Preview, 15 seconds | 300 | 181.9 / 184.3 / 189.7 ms |
| Recording + ISP changes + JPEG capture | 278 | 203.1 / 253.5 / 298.9 ms |

Preview-only PTS -> published fragment was approximately 85.3 ms median;
the browser's displayed-frame buffer was typically 100 ms. Clock RTT was
approximately 14..24 ms, leaving clock-offset uncertainty on the order of
half RTT plus timestamp/presentation semantics. Steady browser decoding was
approximately 30.1 fps; camera output remained 29.99 fps with no >50 ms
timestamp gaps. A second late-joining browser client and manual reconnect
also decoded correctly. Under combined load the recorded file contains
412 frames at 29.992 fps, followed by three successful recording cycles.

These are not optical glass-to-glass measurements or a guarantee of
less than 100 ms on all browsers/networks. Sensor integration/readout relative
to the SDK timestamp, physical display scanout and panel response are not
validated by this software clock method. The tested implementation reaches
the hundreds-of-milliseconds range, not a proven sub-100-ms optical path.

### Media and operational limits

Files go to `/mnt/data/gc2093-web` with exclusive, generated names.
New Web recordings are video-only `.mp4`; photos are 1080p `.jpg`.
Names use Beijing time (UTC+08:00): `YYYYMMDD-hhmmss.mp4` and
`YYYYMMDD-hhmmss.jpg`, without type prefixes or UUIDs. Same-second collisions
for the same extension are rejected, never overwritten. Existing prefixed
timestamp and UUID names remain supported without renaming files; manual
CLI recording still produces raw H.264.
Recording uses a 32 MiB stop threshold, rejects starts below 40 MiB free, and
stops after one hour. Already queued packets still drain during finalization.
Completed files can be downloaded or selected for deletion from the page.
Partial recordings use `.mp4.part` and are not offered as completed files;
write/finalization failures are surfaced and retained for manual recovery.
Never reuse the same SD card as an unlimited recorder without freeing space.
Only explicitly selected completed media can be deleted, after confirmation.
Deletion retains the same Host/session/Origin/control-header protections as
ISP actions, rejects traversal, symlinks, partial files, active/saving recordings
and duplicates, and
validates the whole request before deleting anything. I/O failure reports
already deleted names, not an atomic-success claim. The UI batches large
selections into bounded 100-file requests; listings no longer silently stop
at 100 files. Path, remaining capacity and reserve appear beside the file-list
heading, not in the exposure status.

### Compact controls and direct MP4 recording (2026-11-15)

All seven exposed ISP controls are right-side sliders, with automatic exposure
at the top. Exposure is an integer microsecond; all three gains use raw integer
units with 1024 = 1x and step 1. Decimal labels retain the exact 1/1024 value
(for example 1.0009765625x); there is no three-decimal rounding on submission.
Pointer input only changes the label until release, then applies automatically.
Manual exposure/gain changes switch off AE; ISP requests are serialized.
Polling cannot overwrite an active drag or pending update. Manual labels show
requested values; actual sensor-quantized values remain available in
`/api/status`, without duplicating the slider values beneath the controls.

The compact row above the right-side runtime statistics shows resolution/fps,
exposure mode, muted state and the
software display-delay estimate. Fixed-width, tabular-number slots were checked
with 9, 99, 100, 999 and 1000 ms: positions and overall widths are identical.
Fullscreen targets the preview container, retaining its exit button. JPEG
preview loads the original file inline in a scrollable dialog: 1:1 renders at
natural 1920x1080 dimensions, with an optional fit-to-window toggle.
Concurrent initial status requests once exposed a null-codec startup race;
preview now uses the returned status snapshot even when a newer polling
request supersedes that refresh. Desktop and mobile first playback, not merely
video metadata availability, are checked.

Each recording gets an independent FFmpeg copy-only muxer fed by the existing
bounded writer queue. FFmpeg inherits the exclusively created `.mp4.part` FD,
writes a seekable MP4 directly, and finishes its index after input EOF. No
second raw-H.264 disk copy, CPU video encoding or stop-time remux is needed.
After successful muxer exit, file flush/fsync and non-overwriting publication
finish before the API reports success. MP4 timestamps use nominal 30 fps;
SDK-PTS-based capture statistics remain approximately 29.99 fps.
Failed muxers leave an unlisted partial and an explicit warning. JPEG now also
uses `.jpg.part` and atomic publication, so a file list/download never exposes
an in-progress photo.

Real-board Chrome validation, AE on, current 0/0/64 sharpening/YNR reference,
with temporary slider changes and three JPEGs while recording:

| Measurement | Result |
| --- | --- |
| Recorded MP4 | 1920x1080 H.264, video-only, all 332 frames decoded |
| SDK recording / capture rate | 29.9914 / 29.9915 fps; zero >50 ms gaps |
| Three hardware photos including durable save | 0.221 / 0.235 / 0.664 s |
| Stop including MP4 finalization/fsync | 0.503 s |
| Browser playback under combined load | approximately 29.73 fps |
| SDK PTS -> display software estimate | median 194.1 ms, p95 228.4 ms |
| Earlier complete MP4 run | 335 decoded frames, 29.9897 fps; photos 0.223..0.747 s |

Real mouse release, polling during a 2.2-second drag, keyboard 1/1024 gain
increments, rapid serialized changes, auto/manual switching, actual fullscreen,
1:1/fit image dimensions, selected deletion with increased free space, and
390px mobile layout/playback all pass. Existing media name/size inventory was
unchanged after deleting only the test's own files; prior ISP settings were
restored. Host regressions include actual MP4 decode, muxer/write failure,
no-overwrite, safe deletion and the preview startup race (Node.js if available).
These short runs do not establish hour-long reliability or a universal
sub-second SD-card save guarantee.

Final deployed Python/HTML SHA-256 values match the host sources; the native
hardware-JPEG program is unchanged. All 20 host regressions pass. The complete
browser suite also passes against the final formal service: 352 decoded MP4
frames at 29.9905 SDK fps, camera 29.9916 fps with zero gaps, three durable JPEG
saves in 0.365 / 0.865 / 0.280 seconds, and MP4 stop/finalization in 0.309 seconds.
Display software estimates are 176.5 ms median, 210.2 ms p95, 220.8 ms maximum.
Deleting the last saved file clears its status; finished recorder/logging worker
references are pruned on subsequent launches. Test media are removed and the
original media inventory and ISP settings restored. Every graceful service
replacement returned ION usage to zero; no board reboot was needed.

The compact-layout follow-up aligns the desktop AE checkbox/label's top with
the actual video viewport's top, and the control panel's bottom with the left
display card's bottom using ResizeObserver, including after fullscreen exit.
This includes the card's padding and border, not just the image edge. The outer panel
starts level with the left card, rather than incorrectly aligning only its
border with the picture while leaving AE inset below it. Resolution/fps,
exposure mode, muted state and display delay now share a compact row immediately
above brightness/frame/gap counts, rather than beside the title.
Browser checks compare actual checkbox/label edges and inline baseline markers
for the single status row. AE's checkbox is left of its label, with reset on the same row to the
right. Only brightness, frame count and >50ms-gap count remain below the sliders.
File size stays on the filename's row; narrow screens ellipsize long names
without losing the complete download filename or title. One operation-message
slot sits below runtime statistics and above the right-side record/photo
buttons, replacing the separate recording/result lines.
Cached recording status and repeated old warnings cannot overwrite a newer
photo/action message. All 21 host regressions pass; read-only browser checks
cover 1440/1280/1024/390px layouts and fullscreen recovery. HTML is atomically
hot-deployed without restarting the camera, changing its ISP or interrupting
recording. One record button switches between start and stop; waiting for an
IDR is still stoppable, while in-flight requests and final saving disable it.
Polling cannot re-enable a pending request; failed starts surface the error and
become retryable after a successful status refresh. The redundant page-refresh
button is removed; normal browser refresh does not stop recording. Browser tests
intercept recording POSTs rather than changing user recordings, verify start,
reload-while-recording, restored stop state and stop, and retain the four-width
layout/fullscreen checks. The targeted Node regressions cover duplicate clicks,
polling during a request, saving and failure recovery.

The right-side footer retains the matched display-card bottom edge. The two
buttons are centered at one-third and two-thirds of the panel width; the photo
button is labeled "抓拍照片". Slider rows share
the remaining height; 1001..1120px desktop widths use tighter heading/range spacing
and panel gaps. Long operation messages wrap into a scrollable two-line area
instead of overlapping sliders or pushing buttons outside the panel. Live Chrome
checks cover 1440/1280/1120/1024/1001/390px, footer ordering, non-overlapping sliders,
one button row and its center positions, playback, mocked recording
start/browser-refresh/stop and fullscreen
recovery. All 22 host regressions pass, including new generated names,
same-second no-overwrite and legacy listing/download/deletion compatibility.
The filename-update smoke test saves `20261115-234401.jpg` in 0.367 s and
`20261115-234402.mp4` with 53 frames at 29.9912 SDK fps. Host FFmpeg decodes
both 1920x1080 files completely; MP4 has only an H.264 video stream. Only those
test files are deleted; existing media names/sizes and the user's AE/manual-gain,
0/0/0 sharpening/YNR settings are preserved. The required backend replacement
returns ION to zero before restart, without rebooting the board. Subsequent
HTML spacing updates retain the new service and token.

### Hardware JPEG snapshots (2026-11-15)

The previous GOP decode/software-JPEG path took approximately 10..12 seconds
and has been removed. The native service now obtains a fresh 1920x1080 NV21
frame directly from VPSS and sends it to VENC channel 1 (`PT_JPEG`, quality 90,
4 MiB stream buffer). Channel 0 continues hardware H.264 recording. The CPU
only handles orchestration, copying compressed packets, transport and file I/O;
there is no CPU demosaicing, H.264 photo decoding or JPEG encoding.

The root-only `/run/gc2093-photo.sock` stream socket returns a 16-byte
little-endian `<4sIQ>` header: `GCJP`, JPEG length, source PTS in microseconds.
`GCER` returns an explicit SDK error instead. Old VPSS user-queue frames are
released until a frame PTS reaches the request's `CVI_SYS_GetCurPTS()` value.
JPEG stream/frame resources are released before responding. Python enforces a
3-second socket timeout, 4 MiB limit, valid JPEG boundaries and one active photo
request. It uses exclusive creation, flush and fsync before reporting success;
the UI shows the measured elapsed time.

JPEG initialization follows the SDK sample's module, channel and JPEG parameter
setup, including explicit crop rectangle/frame-rate settings. Earlier
incomplete setups stalled inside SDK calls despite their nominal timeouts;
the single necessary field has not been isolated. Both the unmodified SDK's
standalone JPEG and simultaneous H.264/JPEG file-input examples also encoded
successfully. The encoder's default short APP9 frame-index marker caused
FFmpeg APP-field warnings; a custom standard SOI/DQT/DHT/SOF0 marker order
removes it. All eight final JPEGs decode without warnings.

Final real-board/Chrome test, automatic exposure, sharpen=0, presharpen=0,
hardware YNR=64, recording and preview active throughout:

| Measurement | Result |
| --- | --- |
| Eight HTTP photo requests, including durable file save | 0.322..0.430 s; median 0.355 s |
| Fresh-frame acquisition + hardware encoding/IPC | 0.075..0.106 s |
| JPEG write/flush/fsync | 0.223..0.292 s |
| Photo format | 1920x1080 JPEG, approximately 1.39 MB, quality 90 |
| Recording | 229 fully decoded frames, 29.9906 fps |
| Camera stream | 29.9907 fps, zero >50 ms timestamp gaps |
| Browser playback during photo requests/downloads | 30.00 fps |
| SDK PTS -> display software estimate | median 171.8 ms, p95 198.1 ms, max 227.8 ms |
| Input/remux queues sampled after each photo | both zero |

An immediately preceding eight-photo run also passed (0.296..0.378 s,
approximately 29.94 browser fps). The current 256-byte FFmpeg input packet
setting is retained; the final numbers above use that setting. The timing
window excludes downloading the entire recording. The photo button was also
tested through the actual UI. Normal SIGTERM removes both Unix sockets,
restores ISP settings and returns ION allocation to zero; subsequent startup
and repeated capture pass.

The deployed native/Python/HTML files were SHA-256 matched to the local
artifacts. The formal service's actual photo button saved a JPEG in 0.32 s;
its subsequent 1644-frame recording runs at 29.9906 fps and decodes completely.
The running session uses sharpen=0, presharpen=0 and YNR=64. These are not
startup defaults: after restarting Web, reselect them using the page if
wanted, or compare the initial settings using reset.

These are not unconditional sub-second guarantees. With SDK defaults in the
same extremely dark scene, AE reached ISO 100000..160000 and YNR strength was
zero while both sharpen stages were 32. Even QP 51 could not hold the nominal
8192 kbps CBR target: a four-second diagnostic produced approximately 14.4 MB.
Photos were approximately 1.65 MB; capture/encoding still took roughly
0.17..0.45 seconds, but concurrent SD writes pushed full HTTP saves to
approximately 0.5..1.44 seconds. High-bitrate preview plus large downloads
also caused seconds of lag/reconnections. This is not a calibrated low-light
image-quality result: the current scene is mostly amplified noise.

YNR=64 and disabled sharpening are an explicitly selected, reversible test
reference, not new sensor defaults or a dedicated tuning file. Exposure
remains automatic; neither gain nor shutter was lowered to manufacture the
speed result. Strong noise reduction can sacrifice real detail. Use the live
controls/reset to compare in adequate light. A faster/less-full SD card,
lower JPEG quality if later exposed, and proper sensor/ISO-dependent tuning
are separate improvements, not reasons to omit fsync or claim hard deadlines.

Recording writes and final fsync now run in a separate worker, outside the
camera condition lock. Its own queue is bounded to 90 frames/8 MiB. If storage
cannot keep up, recording stops at the last queued complete frame, drains and
finalizes those frames, and reports a warning while preview/capture continue.
The UI shows the saving state and rejects a new recording until finalization
finishes. A host test blocks the storage writer, exhausts its queue and checks
that capture/status remain responsive and the saved prefix is complete.
MP4-history byte accounting and new-fragment selection avoid repeated
Python scans of the complete history on every output frame.

No settings are persisted to the tuning bin. Web service exit restores the
ISP snapshot and finalizes an active recording on normal SIGINT/SIGTERM.
SIGKILL, kernel failure and power loss cannot guarantee cleanup.

Default binding is only the board USB address, `192.168.2.9:8080`; `--bind` and
`--port` can be specified explicitly. Access tokens, Host checks and
same-origin JSON control headers protect local actions; there is no TLS.
Use only a trusted local/USB connection, not an Internet-facing listener.
Do not run the manual camera recorder simultaneously with the Web service;
the existing camera lock rejects the second process.

Real Chrome testing decoded 1080p preview continuously, exercised the manual
exposure form and sharpening slider, captured JPEG while recording, stopped
and downloaded the recording, reconnected preview and checked the 390-pixel
mobile layout without horizontal overflow or JavaScript errors. The final
combined test saved 354 frames at 29.990 fps, followed by three start/stop
cycles (37/22/37 frames), with no >50 ms camera timestamp gaps.
All four final recordings decode completely; SIGTERM during another active
recording finalizes a further 52 decodable frames. The original CLI recorder
also passes a three-second regression (92 frames, approximately 29.99 fps).
The earlier combined test saved 360 frames at 29.990 fps and the downloaded
video decoded completely; downloaded JPEG is 1920x1080. Normal shutdown
returns ION to zero and removes the ISP socket. These are short-run checks,
not hour-scale, public-network or all-browser validation.

Host checks:

```sh
python3 licheervnano-dev-log/check-gc2093-web.py
python3 licheervnano-dev-log/check-gc2093-snapshot.py
python3 licheervnano-dev-log/check-gc2093-video.py
python3 licheervnano-dev-log/check-gc2093-photo.py
```

The packager includes the Web Python/HTML files and runs the Web host tests;
Python 3 and FFmpeg must exist on the target image. They are present on the
tested board. No Python packages, Web framework or Node runtime are required
on the board.

## Failure handling

The demo refuses to run without the matching CIF protection parameters, and
refuses a configuration using another sensor, WDR, MCLK, hardware sync or GPIO
switching. A lock prevents simultaneous instances of this demo, but does not
coordinate other camera applications. Frame waits have timeouts. Interrupted
or failed saves remove the incomplete file. SIGINT/SIGTERM request cleanup;
SIGKILL, kernel faults or power loss cannot guarantee it.

ID failure may mean RESET remains asserted, incorrect I2C wiring/address,
power problems or hardware damage. Do not force a RESET level or enable MCLK
to make this experiment proceed. Report the failure and obtain module RESET
information before changing the policy.

On failure, record the full command output/exit code, `uname -a`, `dmesg`,
`cat /sys/module/soph_mipi_rx/parameters/external_sensor_clock`,
`cat /sys/module/soph_mipi_rx/parameters/skip_sensor_reset`, and photos of wiring.
If ID succeeds but frames time out, investigate CSI lane order/P-N polarity,
PLL/timing and the module's streaming configuration separately.

## Build and verification

Use the existing Ubuntu 22.04 build container. Load `build/cvisetup.sh` and
`defconfig sg2002_licheervnano_sd`. Build U-Boot with
`KCFLAGS=-DGC2093_EXTERNAL_CLOCK`, CIF with `LOCALVERSION=-tag-`,
the GC2093 sensor library with `GC2093_EXTERNAL_24M=1`, and `sensor_test` with
`GC2093_PHOTO=1 SAMPLE_STATIC=1 SENSOR0_TYPE=GCORE_GC2093_MIPI_2M_30FPS_10BIT`.
The relevant Makefiles require PWD to name their own directory when using `make -C`.
Rebuild sensor objects when changing the oscillator option; do not reuse
objects from the default 27 MHz build.

From the workspace, after compilation:

```sh
docker run --rm --pull never --user "$(id -u):$(id -g)" \
  --volume "$PWD:$PWD" --workdir "$PWD" --env GC2093_CAMERA_TEST=1 \
  --env GC2093_IMAGE_NAME=2026-11-15-gc2093-raw-preview.img \
  --env PAGER=cat --env DEBUGFS_PAGER=cat --entrypoint /bin/bash \
  licheervnano-build-ubuntu:22.04 \
  LicheeRV-Nano-sdk/licheervnano-dev-log/package-auo620-test.sh \
  LicheeRV-Nano-sdk/install/soc_sg2002_licheervnano_sd/images/2026-11-08-06-23-a84002.img
```

The packager uses SDK e2fsprogs 1.47.0 and matching libraries, validates ext4,
module vermagic and embedded files, checks the U-Boot test compilation flag,
updates/reads back FIP on FAT, and verifies partition geometry and rootfs bytes.
Final images go to `install/soc_sg2002_licheervnano_sd/images`; packages and
SHA256SUMS go to a single development directory. Intermediate files are removed.
The transfer package alone is not a safe upgrade from an old image: the early
U-Boot pinmux protection is also required. Use the complete camera test image.

Host tests exercise the real PPM saver with mocked frame memory: valid pixels,
stride padding, refusing overwrite, invalid plane length and interruption cleanup.
`check-gc2093-video.py` exercises the real recording function with SDK headers
and a mocked encoder: binding/start order, packet offsets, duration, no
overwrite, signal finalization, timestamp/write/SDK errors, VI DMA teardown
order and cleanup.
They do not emulate VI/ISP or verify camera communication. Cross-compilation
and image checks alone do not prove hardware compatibility. The board validation
above covers hardware ISP photography, RAW capture and 10/60-second hardware
video recording. No SD card is flashed by these scripts.

## Flashing and rollback

Use a spare SD card or back up the current card. Check SHA256SUMS first.
Identify the whole card using `lsblk -o NAME,SIZE,MODEL,TRAN,MOUNTPOINTS`, unmount
its partitions, and replace `/dev/sdX` below with the confirmed card device.
This destroys existing data on that device.

```sh
sudo dd if=2026-11-15-gc2093-raw-preview.img of=/dev/sdX bs=4M conv=fsync status=progress
sudo cmp -n "$(stat -c %s 2026-11-15-gc2093-raw-preview.img)" 2026-11-15-gc2093-raw-preview.img /dev/sdX
sync
```

First boot with the camera disconnected to confirm SSH and both CIF flags.
Then disconnect power, install the verified camera cable and boot again.
Rollback by reflashing the preserved previous image with the camera unplugged.
Do not connect this RESET-on-pin-18 module under a previous MCLK-on-pin-18 image.
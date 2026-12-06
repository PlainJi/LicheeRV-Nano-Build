# LicheeRV Nano applications

Screen, camera and Web application code lives here, not in the development log.
Drivers remain in the SDK's `middleware/` and `osdrv/` directories; boot services
and board configuration remain in the Buildroot board overlay.

| Files | Purpose |
| --- | --- |
| `auo620-display.c/.h`, `auo620-test.sh` | Shared display adapter and panel test |
| `lvgl-demo/`, `build-lvgl-demo.sh` | LVGL benchmark adapter and build |
| `auo620-video.c`, `auo620-player.py`, `auo620-video-start`, `build-auo620-video.sh` | Hardware video player |
| `gc2093-*.py/.sh/.html/.ini`, `gc2093-web-start` | Camera control, capture and Web application |
| `check-*.py` | Host regression tests and image audit |
| `package-auo620-test.sh` | Combined image packaging |
| `build-environment.Dockerfile` | SDK build environment |
| `*.tar.gz` | Existing SDK and host configuration archives |

Run builds from the SDK root in the existing build environment:

```sh
bash demo/licheervnano/build-lvgl-demo.sh
bash demo/licheervnano/build-auo620-video.sh
bash demo/licheervnano/package-auo620-test.sh BASE_IMAGE
```

Build outputs remain under `install/soc_sg2002_licheervnano_sd/development/`.
Installed `/opt/` paths and board startup behavior are unchanged.

Development and validation records:
[overview](../../licheervnano-dev-log/README.md),
[screen](../../licheervnano-dev-log/auo620-validation.md),
[camera](../../licheervnano-dev-log/gc2093-validation.md).

## Camera selection

The backend supports the existing externally clocked GC2093 module and the
official Sipeed OS04A10 connected directly through the 22-pin FPC. Build it with
`bash demo/licheervnano/build-camera-web.sh` in the Ubuntu 22.04 build container.
The `/opt/gc2093-test/` installation path is retained for compatibility.

After powering off to replace a camera, select its profile on the board:

```sh
/opt/gc2093-test/camera-select os04a10
# For the original GC2093 module:
/opt/gc2093-test/camera-select gc2093
```

Selection is stored in `/etc/camera-model` and applied on boot. Do not hot-plug
the FPC. Selection is explicit: automatic probing does not switch RESET or
clock configurations. The Web page displays the selected model and matching
gain limits; an incorrect/unavailable sensor produces an offline error.

OS04A10 uses four CSI data lanes and the module oscillator; only this profile
allows the SDK's sensor RESET sequence. GC2093 retains its clock/RESET
protection. The OS04A10 input is hardware-scaled to the existing 1920x1080 Web,
recording and JPEG format. The stock OS04A10 register set on this module
delivers about 24 fps, so H.264 timing and both MP4 muxers use 24 fps;
GC2093 remains at 30 fps. Separate optional tuning files avoid applying
GC2093 tuning to OS04A10.

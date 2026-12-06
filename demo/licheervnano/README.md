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

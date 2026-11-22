Combined image acceptance, 2026-11-22

Packaging regression summaries:
Ran 31 tests in 4.147s
OK (skipped=5)
Image: /home/plain/project/licheerv-nano/LicheeRV-Nano-sdk/install/soc_sg2002_licheervnano_sd/images/2026-11-22-auo620-gc2093-web-offline-test.img
Checks passed: command table, module vermagic, injected file readback, ext4, partition table and image payload.

Complete host Web regressions (including Node tests):
.............Camera Web ready: http://192.168.2.9:8080/
PID: 205436. Trusted local link only; no TLS. Ctrl-C stops the service and finalizes recording.
..................
----------------------------------------------------------------------
Ran 31 tests in 4.346s

OK

Final image audit:
MATCH /opt/gc2093-test/gc2093-photo
MATCH /opt/gc2093-test/soph_mipi_rx.ko
MATCH /opt/gc2093-test/README.md
MATCH /etc/gc2093-photo.ini
MATCH /mnt/system/ko/loadsystemko.sh
MATCH /mnt/system/ko/soph_mipi_rx.ko
MATCH /mnt/system/ko/soph_mipi_tx.ko
MATCH /opt/auo620-test/sample_dsi
MATCH /opt/auo620-test/auo620-test.sh
MATCH /etc/init.d/S49ntp
MATCH /etc/ntp.conf
MATCH /etc/init.d/S50sshd
MATCH /etc/ssh/sshd_config
MATCH /opt/gc2093-test/gc2093-web.py
MATCH /opt/gc2093-test/gc2093-web.html
MATCH /opt/gc2093-test/gc2093-web-start
MATCH /opt/gc2093-test/gc2093-photo.ini
MATCH /opt/gc2093-test/gc2093-photo.sh
MATCH /opt/gc2093-test/gc2093-video.sh
MATCH /opt/gc2093-test/gc2093-ctl.sh
MATCH /opt/gc2093-test/gc2093-raw-preview.py
MATCH /etc/init.d/S00kmod
MATCH /etc/init.d/S02config
MATCH /etc/init.d/S08usbdev
MATCH /etc/init.d/S30gadget_nic
MATCH /etc/init.d/S31rndis_internet
MATCH /etc/init.d/S99gc2093-web
SSH public keys, root ownership and 0700/0600 modes verified
RISC-V Python/FFmpeg/NTP/SSH dependency closure: 30 files
BOOT kernel and partition geometry match compatible base
BOOT MATCH usb.dev
BOOT MATCH usb.ncm
BOOT MATCH usb.rndis
BOOT MATCH rndis.ipv4_address
BOOT MATCH usb.rndis.host_mac
BOOT MATCH usb.rndis.dev_mac
BOOT MATCH fip.bin
e2fsck 1.47.0 (5-Feb-2023)
Pass 1: Checking inodes, blocks, and sizes
Pass 2: Checking directory structure
Pass 3: Checking directory connectivity
Pass 4: Checking reference counts
Pass 5: Checking group summary information
rootfs: 34150/102544 files (0.1% non-contiguous), 205303/409600 blocks
FINAL IMAGE VERIFIED /home/plain/project/licheerv-nano/LicheeRV-Nano-sdk/install/soc_sg2002_licheervnano_sd/images/2026-11-22-auo620-gc2093-web-offline-test.img
SHA256 afd39c2e9e23e4d36f5ad11fd5dffc65b139a6bf5b1ed4b623b5fead87a379b8

Fresh-image/board equivalence and offline browser acceptance:
Current board matches 26 fresh-image runtime payload files and 30 ELF/runtime libraries
Installed public-key authorization matches fresh image; SSH BatchMode login succeeded
192.168.2.9 HTTP 200; online; fps 29.9899 gaps 0
10.253.38.1 HTTP 200; online; fps 29.9899 gaps 0
Live hardware H.264 preview initialization received
Fresh-image Web startup failure: page/status/files HTTP 200; offline diagnostic: Camera/FFmpeg output ended
Offline: /api/photo HTTP 503
Offline: /api/record/start HTTP 503
Offline: /api/isp HTTP 503
Offline: /preview.mp4 HTTP 503
Offline: /api/preview-clock HTTP 503
Fresh-image offline Host protection: HTTP 403
Fresh-image Chrome UI: exact unavailable message; 11 camera controls disabled; file refresh enabled
Isolated image test stopped and removed; live service remains online: 29.9899 fps, gaps 0

Concurrent hardware media acceptance:
Concurrent hardware JPEG: saved, capture 0.073 s, total 0.14 s
Hardware MP4 recording: saved 119 frames, 29.9902 fps
Downloaded h264 1920x1080: complete FFmpeg decode PASS
Downloaded mjpeg 1920x1080: complete FFmpeg decode PASS
After concurrent capture: live 29.9899 fps; gaps before/after 0 0
Only test-created photo/video deleted; temporary host downloads removed; existing user media untouched

Live CIF protection: external_sensor_clock=Y; skip_sensor_reset=Y.

Observed upstream time-sync limitation (not passed):
Thu Jan  1 00:49:27 UTC 1970
nameserver 192.168.2.100
default via 192.168.2.100 dev usb0
10.253.38.0/24 dev usb1 proto kernel scope link src 10.253.38.1
192.168.2.0/24 dev usb0 proto kernel scope link src 192.168.2.9
  456 root     /usr/sbin/ntpd -g -p /var/run/ntpd.pid
Configured DNS 192.168.2.100 is unavailable: [Errno 111] Connection refused

No new image flash/boot test; company external forwarding and physical screen not re-tested.

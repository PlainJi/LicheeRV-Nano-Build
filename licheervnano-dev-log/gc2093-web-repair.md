.............Camera Web ready: http://192.168.2.9:8080/
PID: 201556. Trusted local link only; no TLS. Ctrl-C stops the service and finalizes recording.
..................
----------------------------------------------------------------------
Ran 31 tests in 4.438s

OK

Board acceptance (192.168.2.9; no system reboot or SD write):
SSH BatchMode login: PASS after public-key installation; directory 0700, file 0600.
Persistent S99gc2093-web service: running after replacement and graceful restart.
Previous ISP mode/sharpen/presharpen/YNR settings restored; no active recording.
Home 192.168.2.9:8080: HTTP 200, online, 29.99 fps.
Company local 10.253.38.1:8080: HTTP 200, online, 29.99 fps.
Forwarded Host 10.20.60.73:8080: accepted; actual company forwarding not tested here.
Host hostile.example and 0.0.0.0:8080: HTTP 403.
Foreign Origin: HTTP 403.
Live preview: HTTP 200, ftyp/moov received; fps 29.9899, gaps 0.
Independent offline test: port 8081, --program /bin/false, no hardware reinitialization.
Offline page/status/files: HTTP 200; state offline, connected false, isp null.
Offline diagnostic: Camera/FFmpeg output ended.
Offline photo/start-recording/ISP: HTTP 503.
Chrome offline: exact unavailable overlay; 11 camera controls disabled; file refresh enabled.
Chrome online: controls enabled, MSE blob attached, displayed fps 29.99.
Offline test process stopped; temporary board files and Chrome profiles removed.
Existing pictures/videos were not backed up, modified or deleted.
Python/full JavaScript/shell/packaging syntax and git diff whitespace checks: PASS.
Optional SSH image injection: disposable ext4 readback, 0700/0600, e2fsck PASS.
No new complete image was generated or flashed during this repair.

Final regression after preserving queued slider editing:
.............Camera Web ready: http://192.168.2.9:8080/
PID: 202805. Trusted local link only; no TLS. Ctrl-C stops the service and finalizes recording.
..................
----------------------------------------------------------------------
Ran 31 tests in 4.387s

OK

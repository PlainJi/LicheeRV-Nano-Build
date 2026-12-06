GC2093 host regressions: RAW/ISP, H.264/control, hardware JPEG, Web/MP4
Negative-test error messages are expected; each runner must exit successfully.


=== check-gc2093-photo.py ===
/tmp/gc2093-photo-check-8_xevib5/black.ppm: File exists
PASS: decimal I2C configuration, CSI mapping, planar/NV21 pixels/stride, no overwrite and failure cleanup
No sensor communication, RESET voltage or physical frame acquisition has been tested.

=== check-gc2093-video.py ===
Live ISP control ready: /tmp/gc2093-video-check-wbbpnqrk/control.sock (root only). Gains use 1024 = 1x.
CVI_ISP_SetExposureAttr failed: 0xffffffff.
ISP control exposure info failed: 0xffffffff.
CVI_ISP_SetExposureAttr failed: 0xffffffff.
CVI_ISP_SetExposureAttr rollback failed: 0xffffffff.
Binding ISP control socket (another recorder or stale socket?): Address already in use
Saved H.264: /tmp/gc2093-video-check-wbbpnqrk/success.h264, 1920x1080, frames=32, bytes=320, PTS fps=30.000, delivery fps=30.000, gaps>50ms=0
Saved H.264: /tmp/gc2093-video-check-wbbpnqrk/service.bin, 1920x1080, frames=32, bytes=320, PTS fps=30.000, delivery fps=30.000, gaps>50ms=0
Live ISP control ready: /tmp/gc2093-video-check-wbbpnqrk/control.sock (root only). Gains use 1024 = 1x.
Saved H.264: /tmp/gc2093-video-check-wbbpnqrk/controlled.h264, 1920x1080, frames=32, bytes=320, PTS fps=30.000, delivery fps=30.000, gaps>50ms=0
/tmp/gc2093-video-check-wbbpnqrk/success.h264: File exists
Saved H.264: /tmp/gc2093-video-check-wbbpnqrk/interrupted.h264, 1920x1080, frames=3, bytes=30, PTS fps=30.000, delivery fps=30.000, gaps>50ms=0 (stopped by signal)
ISP exposure: time=33000 us, ISO=100, AGain=1024, DGain=1024, ISPDGain=1024, average_luma=0, exposure_max=0, fps_raw=3000
ISP AE: bypass=0, mode=0, AE_mode=0, exposure_range=10..100000, AGain_range=0..0, DGain_range=0..0, ISPDGain_range=0..0
ISP modules: BNR=0(mode=0), TNR=0(mode=0,tuning=0), YNR=0(mode=0,tuning=0), CNR=0(mode=0), sharpen=1(mode=0,tuning=0,noise_suppress=0)
ISP auto strength endpoints: BNR=0..0, TNR=0..0, YNR=0..0, CNR=0..0, sharpen=0..0
ISP presharpen: enabled=1, mode=0, noise_suppress=0, gain=0..0
GC2093 tuning file present: no (SDK defaults)
ISP exposure: time=33000 us, ISO=100, AGain=1024, DGain=1024, ISPDGain=1024, average_luma=0, exposure_max=0, fps_raw=3000
Saved H.264: /tmp/gc2093-video-check-wbbpnqrk/diagnostic.h264, 1920x1080, frames=32, bytes=320, PTS fps=30.000, delivery fps=30.000, gaps>50ms=0
Experimental ISP profile: no-sharpen; settings restored at shutdown.
Experimental ISP profile: low-gain; settings restored at shutdown.
Manual reference: 33000 us, 4x sensor gain, 1x digital/ISP gain; not an automatic gain cap. Bright scenes may overexpose.
ISP SetExposureAttr failed: 0xffffffff.
Experimental ISP profile: low-gain; settings restored at shutdown.
Manual reference: 33000 us, 4x sensor gain, 1x digital/ISP gain; not an automatic gain cap. Bright scenes may overexpose.
ISP SetPreSharpenAttr failed: 0xffffffff.
Experimental ISP profile: no-sharpen; settings restored at shutdown.
VI DisableChn failed: 0xffffffff.
VENC stream stalled for two seconds.
VENC signalled readiness without stream packs.
Invalid encoded packet 0.
Non-increasing encoded frame timestamp.
Writing H.264 stream: No space left on device
VENC StartRecvFrame failed: 0xffffffff.
VENC DestroyChn failed: 0xffffffff.
ISP QueryExposureInfo failed: 0xffffffff.
Live ISP control ready: /tmp/gc2093-video-check-wbbpnqrk/control.sock (root only). Gains use 1024 = 1x.
VENC stream stalled for two seconds.
PASS: bound-input startup order, packet offsets, timed recording, no overwrite, signal finalization, ISP diagnostics/profile restoration, stream/write/SDK failures, live ISP commands/socket acknowledgements/validation/rollback/reset, VI DMA teardown order and resource cleanup
Mocked encoder only; real frame rate and playable H.264 require board verification.

=== check-gc2093-snapshot.py ===
Photo could not obtain a fresh camera frame.
Expected uncompressed 1920x1080 NV21 photo frame.
JPEG SetModParam: ffffffff
JPEG SetModParam.
JPEG CreateChn: ffffffff
JPEG CreateChn.
JPEG SendFrame: ffffffff
JPEG SendFrame.
Invalid JPEG packet count.
JPEG GetStream: ffffffff
JPEG GetStream.
Invalid JPEG packets.
JPEG DestroyChn: ffffffff
JPEG DestroyChn failed.
Binding photo socket: Address already in use
PASS: fresh VPSS snapshots, JPEG initialization/pack offsets, error cleanup and root-only IPC

=== check-gc2093-web.py ===
test_buffer_budget_and_stale_camera (__main__.WebTests) ... ok
test_cancel_pending_and_never_overwrite_final (__main__.WebTests) ... ok
test_deletion_protects_active_saving_and_clears_deleted_saved_status (__main__.WebTests) ... ok
test_file_listing_does_not_hide_files_after_first_hundred (__main__.WebTests) ... ok
test_frame_protocol_and_box_validation (__main__.WebTests) ... ok
test_http_access_control_commands_and_downloads (__main__.WebTests) ... ok
test_isp_requests_and_status (__main__.WebTests) ... ok
test_latest_operation_is_not_replaced_by_cached_recording_status (__main__.WebTests) ... ok
test_low_storage_and_write_errors_are_visible (__main__.WebTests) ... ok
test_per_frame_sync_flags_and_decode_time (__main__.WebTests) ... ok
test_photo_errors_are_visible_and_release_busy_lock (__main__.WebTests) ... ok
test_photo_uses_hardware_jpeg_and_preserves_existing_file (__main__.WebTests) ... ok
test_preview_history_keeps_idr_and_timestamp_alignment (__main__.WebTests) ... ok
test_preview_uses_its_status_snapshot_when_poll_supersedes_refresh (__main__.WebTests) ... ok
test_real_mp4_is_playable_without_reencoding (__main__.WebTests) ... ok
test_record_starts_at_next_keyframe_and_restores_headers (__main__.WebTests) ... ok
test_recording_toggle_blocks_duplicate_requests_and_recovers_after_failure (__main__.WebTests) ... ok
test_remux_failure_does_not_publish_partial_recording (__main__.WebTests) ... ok
test_repeated_recordings_release_finished_worker_references (__main__.WebTests) ... ok
test_selected_deletion_validates_whole_batch_and_reports_partial_failure (__main__.WebTests) ... ok
test_slow_storage_cannot_block_capture_or_preview (__main__.WebTests) ... ok
test_timestamp_names_and_same_second_collision (__main__.WebTests) ... ok

----------------------------------------------------------------------
Ran 22 tests in 1.906s

OK

All four GC2093 regression runners passed.

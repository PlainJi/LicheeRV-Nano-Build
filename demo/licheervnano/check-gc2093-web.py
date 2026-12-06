#!/usr/bin/env python3
import base64
import http.client
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import queue
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch


spec = importlib.util.spec_from_file_location("camera_web", Path(__file__).with_name("gc2093-web.py"))
web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(web)
SPS = b"\0\0\0\1\x67header"
PPS = b"\0\0\0\1\x68header"
IDR = b"\0\0\0\1\x65keyframe"
PFRAME = b"\0\0\0\1\x41predicted"
ISP = (
    "OK mode=auto actual: exposure_us=8000 again=2048 dgain=1024 isp_gain=1024 ISO=200 luma=50 fps_raw=3000\n"
    "requested_manual: exposure_us=8000 again=2048 dgain=1024 isp_gain=1024 (1024=1x)\n"
    "sharpen: enabled=1 mode=0 gain=32 auto_endpoints=32..32\n"
    "presharpen: enabled=1 mode=0 gain=32 auto_endpoints=32..32\n"
    "ynr: enabled=1 mode=0 strength=0 auto_endpoints=0..0"
)


def box(kind, data):
    return struct.pack(">I4s", len(data) + 8, kind) + data


def fragment(index, keyframe=False):
    tfhd = box(b"tfhd", struct.pack(">IIIII", 0x020038, 1, 3000, 10, 0x01010000))
    tfdt = box(b"tfdt", struct.pack(">IQ", 0x01000000, index * 3000))
    trun = struct.pack(">IIi", 5 if keyframe else 1, 1, 100)
    if keyframe:
        trun += struct.pack(">I", 0x02000000)
    return box(b"moof", box(b"traf", tfhd + tfdt + box(b"trun", trun)))


def photo_client(packet):
    client = MagicMock()
    client.__enter__.return_value = client
    client.makefile.side_effect = lambda *args, **kwargs: io.BytesIO(packet)
    return client


class RecordingMuxer:
    exit_code = 0

    def __init__(self, args, **options):
        self.arguments = args
        if args[args.index("-c:v") + 1] != "copy":
            raise AssertionError("Recording must not re-encode video")
        fd, = options["pass_fds"]
        if args[-1] != f"/proc/self/fd/{fd}":
            raise AssertionError("Recording must use the exclusively created file")
        self.stdin = os.fdopen(os.dup(fd), "wb", buffering=0)
        self.stderr = io.BytesIO()
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = self.exit_code
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def kill(self):
        self.returncode = -9


class WebTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="gc2093-web-check-")
        self.output = Path(self.temporary.name)
        self.camera = web.Camera("unused", "unused", self.output)
        self.camera.control = lambda command: ISP
        self.camera.accept_frame(1000000, SPS + PPS + IDR)
        self.path_sequence = 0
        self.camera._new_path = self.new_path
        self.muxer_patch = patch.object(web.subprocess, "Popen", RecordingMuxer)
        self.muxer_patch.start()
        self.addCleanup(self.muxer_patch.stop)

    def new_path(self, extension):
        self.path_sequence += 1
        return self.output / f"20261115-0000{self.path_sequence:02d}.{extension}"

    def tearDown(self):
        self.camera.stop()
        self.temporary.cleanup()

    def test_frame_protocol_and_box_validation(self):
        packet = struct.pack("<4sIQ", b"GC29", len(IDR), 123456) + IDR
        self.assertEqual(web.read_frame(io.BytesIO(packet)), (123456, IDR))
        for header in (b"bad!", b"GC29"):
            with self.assertRaises((ValueError, EOFError)):
                web.read_frame(io.BytesIO(struct.pack("<4sIQ", header, web.MAX_FRAME + 1, 0)))
        with self.assertRaises(EOFError):
            web.read_frame(io.BytesIO(packet[:-1]))
        box = struct.pack(">I4s", 12, b"moof") + b"test"
        self.assertEqual(web.read_box(io.BytesIO(box)), (b"moof", box))
        with self.assertRaises(ValueError):
            web.read_box(io.BytesIO(struct.pack(">I4s", 0, b"mdat")))

    def test_camera_profiles_validate_config_and_sensor_specific_controls(self):
        directory = Path(__file__).resolve().parent
        for model in ("gc2093", "os04a10"):
            self.assertEqual(web.camera_model(directory / f"{model}-photo.ini"), model)
        config = self.output / "invalid.ini"
        config.write_text("[sensor]\nname=unknown\n")
        with self.assertRaises(ValueError):
            web.camera_model(config)
        self.assertEqual(web.isp_command(
            {"command": "manual", "values": [8000, 68200, 16373, 1024]}, "os04a10"),
            "manual 8000 68200 16373 1024")
        for values in ([8000, 68201, 1024, 1024], [8000, 1024, 16374, 1024]):
            with self.assertRaises(ValueError):
                web.isp_command({"command": "manual", "values": values}, "os04a10")
        self.camera.model = "os04a10"
        self.assertEqual(self.camera.status()["sensor"]["model"], "OS04A10")
        self.camera.start_record()
        arguments = self.camera.record["muxer"].arguments
        self.assertEqual(arguments[arguments.index("-framerate") + 1], "24")

    def test_isp_requests_and_status(self):
        self.assertEqual(web.isp_command({"command": "manual", "values": [33000, 4096, 1024, 1024]}),
                         "manual 33000 4096 1024 1024")
        for body in ([], {"command": []}, {"command": "manual", "values": [40000, 1024, 1024, 1024]},
                     {"command": "sharpen", "values": [True]}, {"command": "auto; reboot"},
                     {"command": "auto", "values": [1]}, {"command": "auto", "extra": 1}):
            with self.assertRaises(ValueError):
                web.isp_command(body)
        parsed = web.parse_isp(ISP)
        self.assertEqual(parsed["actual"]["exposure_us"], 8000)
        self.assertEqual(parsed["sharpen"]["auto_high"], 32)
        self.assertNotIn("1024", parsed["requested_manual"])

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for the preview startup race regression")
    def test_preview_uses_its_status_snapshot_when_poll_supersedes_refresh(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        function = "async function startPreview()" + html.split("async function startPreview()", 1)[1].split(
            '$("preview").addEventListener', 1)[0]
        script = """
const messages = [];
const video = {};
const $ = () => video;
const notice = message => messages.push(message);
const setTimeout = () => {};
const URL = {createObjectURL: () => "blob:test", revokeObjectURL: () => {}};
let latest = null, generation = 0, previewController = null, objectURL = null;
const document = {hidden: false};
const stopPreview = () => { ++generation; };
const retryPreview = () => {};
async function refresh() { return {codec: "avc1.640028"}; }
class MediaSource {
  addEventListener(event, callback) { callback(); }
  static isTypeSupported(mime) { MediaSource.mime = mime; return false; }
}
""" + function + """
startPreview().then(() => {
  if (MediaSource.mime !== 'video/mp4; codecs="avc1.640028"') {
    throw new Error("Superseded refresh must still supply the preview codec snapshot");
  }
});
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for polling startup race regression")
    def test_poll_uses_its_status_snapshot_when_refresh_is_superseded(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        refresh = "async function refresh()" + html.split("async function refresh()", 1)[1].split(
            "async function files()", 1)[0]
        poll = "async function poll()" + html.split("async function poll()", 1)[1].split(
            "\nfor (const name of [...sliders", 1)[0]
        script = """
const assert = require("node:assert/strict");
let latest = null, refreshSequence = 0, resumed = 0;
const requests = [], messages = [];
const api = () => new Promise(resolve => requests.push(resolve));
const $ = () => ({textContent: ""});
const notice = message => messages.push(message);
const resumePreview = () => { resumed++; };
const setTimeout = () => {};
""" + refresh + poll + """
(async () => {
  for (const connected of [true, false]) {
    const first = requests.length, previous = resumed;
    const polling = poll();
    refresh();
    assert.equal(requests.length, first + 2);
    requests[first]({connected});
    await polling;
    assert.equal(latest, null);
    assert.deepEqual(messages, []);
    assert.equal(resumed, previous + (connected ? 1 : 0));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for preview lifecycle regression")
    def test_preview_lifecycle_feeds_frames_while_play_is_pending(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        functions = "let previewRetry" + html.split("let previewRetry", 1)[1].split(
            "async function syncPreviewClock()", 1)[0]
        script = """
const assert = require("node:assert/strict");
const document = new EventTarget(), window = new EventTarget();
document.hidden = false; document.hasFocus = () => true;
let latest = {codec: "avc1.640028"}, generation = 0, previewController = null, objectURL = null;
let noticeKind = "operation", message = "", appended = 0, playCalls = 0, revoked = 0, reads = 0;
const notice = (text, error, kind = "operation") => { message = text; noticeKind = kind; };
const video = new EventTarget();
video.paused = true; video.currentTime = 0; video.buffered = {length: 1, start: () => 0, end: () => .1};
video.pause = () => { video.paused = true; };
video.removeAttribute = () => {};
video.load = () => {};
video.play = () => { playCalls++; return new Promise(() => {}); };
const $ = () => video;
const URL = {createObjectURL: () => "blob:preview", revokeObjectURL: () => { revoked++; }};
let media;
class MediaSource extends EventTarget {
  constructor() { super(); media = this; }
  static isTypeSupported() { return true; }
  addSourceBuffer() {
    const buffer = new EventTarget();
    buffer.appendBuffer = () => { appended++; queueMicrotask(() => buffer.dispatchEvent(new Event("updateend"))); };
    return buffer;
  }
}
Object.defineProperty(video, "src", {set: () => queueMicrotask(() => media.dispatchEvent(new Event("sourceopen")))});
const fetch = async (path, options) => ({
  ok: true, body: {getReader: () => ({read: () => {
    if (reads++ < 2) return Promise.resolve({value: new Uint8Array([1]), done: false});
    return new Promise((resolve, reject) =>
      options.signal.addEventListener("abort", () => reject(new DOMException("abort", "AbortError")), {once: true}));
  }})}
});
""" + functions + """
(async () => {
  const target = new EventTarget(), controller = new AbortController();
  const wait = previewEvent(target, "updateend", controller.signal);
  controller.abort();
  await assert.rejects(wait, {name: "AbortError"});
  const running = startPreview();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(appended, 2, "Pending play() must not block feeding more frames");
  assert.equal(playCalls, 1, "Only one unresolved play() request");
  document.hidden = true;
  document.dispatchEvent(new Event("visibilitychange"));
  await running;
  assert.equal(previewController, null);
  assert.equal(objectURL, null);
  assert.equal(revoked, 1);
  assert.equal(message, "", "Intentional background abort must not surface a failure");
  await startPreview();
  assert.equal(appended, 2, "Hidden pages must not reopen streams");
  document.hidden = false;
  window.dispatchEvent(new Event("focus"));
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(previewController && !previewController.signal.aborted);
  stopPreview();
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for recording-toggle regression")
    def test_recording_toggle_blocks_duplicate_requests_and_recovers_after_failure(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        helpers = "let noticeKind" + html.split("let noticeKind", 1)[1].split("function syncControlHeight", 1)[0]
        toggle = "async function toggleRecording()" + html.split("async function toggleRecording()", 1)[1].split(
            '$("record").onclick', 1)[0]
        script = """
const elements = new Map();
const $ = id => {
  if (!elements.has(id)) elements.set(id,{textContent:"",className:""});
  return elements.get(id);
};
let latest = {recording:null}, serverRecording = null, releaseStart, failStart = false;
const calls = [];
const files = async () => {};
const api = async path => {
  calls.push(path);
  if (path.endsWith('/start')) {
    if (failStart) throw new Error("Insufficient storage");
    await new Promise(resolve => { releaseStart = resolve; });
    serverRecording = {state:"waiting-keyframe"};
    return {name:"video-20261115231939.mp4"};
  }
  serverRecording = null;
  return {saved:{name:"video-20261115231939.mp4",frames:30,fps:29.99},warning:null};
};
async function refresh() { latest = {recording:serverRecording}; updateRecordButton(); }
""" + helpers + toggle + """
(async () => {
  updateRecordButton();
  const starting = toggleRecording();
  await toggleRecording();
  await refresh();
  if (calls.length !== 1 || !$("record").disabled) throw new Error("Duplicate/polling start race");
  releaseStart(); await starting;
  if ($("record").disabled || $("record").textContent !== "停止录像") throw new Error("Missing stop state");
  serverRecording = {state:"saving"};
  await refresh(); await toggleRecording();
  if (calls.length !== 1 || !$("record").disabled || $("record").textContent !== "保存中…") {
    throw new Error("Saving must block toggle");
  }
  serverRecording = {state:"recording"}; await refresh();
  await toggleRecording();
  if (calls[1] !== "/api/record/stop" || $("record").disabled ||
      $("record").textContent !== "开始录像") throw new Error("Stop did not restore start state");
  failStart = true; await toggleRecording();
  if ($("record").disabled || !$("notice").textContent.includes("Insufficient storage")) {
    throw new Error("Failed start must remain visible and retryable");
  }
})();
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for operation-message regression")
    def test_latest_operation_is_not_replaced_by_cached_recording_status(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        messages = "let noticeKind" + html.split("let noticeKind", 1)[1].split("function syncControlHeight", 1)[0]
        refresh = "async function refresh()" + html.split("async function refresh()", 1)[1].split(
            "async function files()", 1)[0]
        script = """
const elements = new Map();
const $ = id => {
  if (!elements.has(id)) elements.set(id, {textContent:"", className:""});
  return elements.get(id);
};
let latest = null, refreshSequence = 0, storage = null, ispPending = 1;
const sliders = [];
const editing = new Set();
const status = {fps:29.99, frames:200, gaps:0, recording:null, warning:null,
  isp:{mode:"auto",actual:{luma:49}},
  last_saved:{name:"video-20261115221528.mp4",frames:147,fps:29.99}};
const api = async () => status;
""" + messages + refresh + """
(async () => {
  await refresh();
  if (!$("notice").textContent.includes("147 帧")) throw new Error("Missing saved-video result");
  notice("照片已保存（0.20 秒）：photo-20261115221537.jpg");
  const photo = $("notice").textContent;
  await refresh(); await refresh();
  if ($("notice").textContent !== photo) throw new Error("Polling replaced latest photo with old video");
  status.recording = {state:"recording",seconds:2,frames:60};
  notice("等待关键帧",false,"record");
  await refresh();
  if (!$("notice").textContent.includes("60 帧")) throw new Error("Missing live recording progress");
  notice(photo);
  await refresh();
  if ($("notice").textContent !== photo) throw new Error("Recording progress replaced latest operation");
  status.warning = "Storage is too slow";
  await refresh();
  if ($("notice").className !== "error") throw new Error("New storage warning was not shown");
  notice(photo);
  await refresh();
  if ($("notice").textContent !== photo) throw new Error("Old warning replaced latest operation");
  if ($("status").textContent !== "亮度 49 · 200 帧 · 帧间隔 >50ms 0 帧") {
    throw new Error("Status contains duplicated exposure/gain values");
  }
})();
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    def test_per_frame_sync_flags_and_decode_time(self):
        self.assertEqual(web.preview_sample(fragment(3, True)), (True, 0.1))
        self.assertEqual(web.preview_sample(fragment(4)), (False, 4 / 30))
        malformed = fragment(1).replace(struct.pack(">IIi", 1, 1, 100),
                                         struct.pack(">IIi", 1, 2, 100))
        for data in (malformed, fragment(1)[:-1], box(b"mdat", b"not-moof")):
            with self.assertRaises(ValueError):
                web.preview_sample(data)

    def test_preview_history_keeps_idr_and_timestamp_alignment(self):
        with self.assertRaises(RuntimeError):
            self.camera.publish_preview(fragment(0, True), b"payload")
        for index in range(100):
            self.camera.mux_pts.append(1000000 + index * 33333)
            self.camera.publish_preview(fragment(index, index % 30 == 0), b"payload")
        self.assertEqual(self.camera.bootstrap_sequence, 91)
        self.assertEqual(len(self.camera.fragments), 90)
        bootstrap = [(sequence, data) for sequence, data in self.camera.fragments
                     if sequence >= self.camera.bootstrap_sequence]
        self.assertEqual(bootstrap[0][0], 91)
        self.assertFalse(self.camera.mux_pts)
        clock = self.camera.clock()
        self.assertEqual(clock["frame"]["media_time"], 99 / 30)
        self.assertAlmostEqual(clock["frame"]["pts_ms"], (1000000 + 99 * 33333) / 1000)
        self.assertEqual(clock["input_queue"], 0)
        self.camera.mux_pts.append(5000000)
        self.camera.bootstrap_sequence = None
        with self.assertRaises(RuntimeError):
            self.camera.publish_preview(fragment(100), b"payload")

    def test_record_starts_at_next_keyframe_and_restores_headers(self):
        started = self.camera.start_record()
        with self.assertRaises(ValueError):
            self.camera.start_record()
        self.camera.accept_frame(1033333, PFRAME)
        self.assertEqual(self.camera.record["frames"], 0)
        self.camera.accept_frame(1066666, IDR)
        self.camera.accept_frame(1099999, PFRAME)
        saved = self.camera.stop_record()["saved"]
        self.assertEqual(saved["frames"], 2)
        self.assertAlmostEqual(saved["fps"], 30, places=2)
        self.assertEqual((self.output / started["name"]).read_bytes(), SPS + PPS + IDR + PFRAME)
        self.assertEqual(len(self.camera.files()), 1)
        self.assertFalse(list(self.output.glob("*.part")))
        with self.assertRaises(ValueError):
            self.camera.stop_record()

    def test_cancel_pending_and_never_overwrite_final(self):
        started = self.camera.start_record()
        self.assertIsNone(self.camera.stop_record()["saved"])
        self.assertFalse((self.output / started["name"]).exists())
        started = self.camera.start_record()
        self.camera.accept_frame(1033333, IDR)
        final = self.output / started["name"]
        final.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.camera.stop_record()
        self.assertEqual(final.read_bytes(), b"existing")
        self.assertTrue(final.with_suffix(".mp4.part").exists())

    def test_timestamp_names_and_same_second_collision(self):
        fixed = web.datetime(2026, 11, 15, 21, 12, 34, tzinfo=web.MEDIA_TIMEZONE)
        with patch.object(web, "datetime") as clock:
            clock.now.return_value = fixed
            name = web.Camera._new_path(self.camera, "jpg")
            self.assertEqual(name.name, "20261115-211234.jpg")
            self.assertEqual(web.Camera._new_path(self.camera, "mp4").name, "20261115-211234.mp4")
            name.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                web.Camera._new_path(self.camera, "jpg")
            name.unlink()
            name.symlink_to(self.output / "missing")
            with self.assertRaises(FileExistsError):
                web.Camera._new_path(self.camera, "jpg")

    def test_real_mp4_is_playable_without_reencoding(self):
        self.muxer_patch.stop()
        data = web.subprocess.check_output([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
            "-i", "color=gray:size=320x240:rate=30", "-frames:v", "35",
            "-c:v", "libx264", "-threads", "1", "-bf", "0", "-g", "30",
            "-x264-params", "aud=1", "-f", "h264", "pipe:1",
        ], timeout=10)
        packets = [packet for packet in re.split(b"(?=\x00\x00\x00\x01\x09)", data) if packet]
        self.assertEqual(len(packets), 35)
        started = self.camera.start_record()
        for index, packet in enumerate(packets):
            self.camera.accept_frame(1033333 + index * 33333, packet)
        result = self.camera.stop_record()
        path = self.output / started["name"]
        self.assertEqual(path.suffix, ".mp4")
        self.assertEqual(result["saved"]["frames"], 35)
        info = json.loads(web.subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries",
            "stream=codec_name,width,height,nb_frames,r_frame_rate", "-of", "json", str(path),
        ], timeout=10))["streams"][0]
        self.assertEqual(info, {"codec_name": "h264", "width": 320, "height": 240,
                                "r_frame_rate": "30/1", "nb_frames": "35"})
        web.subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
                           check=True, timeout=10)

    def test_remux_failure_does_not_publish_partial_recording(self):
        with patch.object(RecordingMuxer, "exit_code", 7):
            started = self.camera.start_record()
            self.camera.accept_frame(1033333, IDR)
            with self.assertRaisesRegex(RuntimeError, "MP4 remux failed"):
                self.camera.stop_record()
        self.assertFalse((self.output / started["name"]).exists())
        self.assertTrue((self.output / started["name"]).with_suffix(".mp4.part").exists())
        self.assertEqual(self.camera.files(), [])
        self.assertIsNone(self.camera.last_saved)
        self.assertIsNone(self.camera.last_error)
        with patch.object(web.subprocess, "Popen", side_effect=FileNotFoundError("FFmpeg missing")):
            with self.assertRaises(FileNotFoundError):
                self.camera.start_record()
        self.assertEqual(len(list(self.output.glob("*.part"))), 1)

    def test_repeated_recordings_release_finished_worker_references(self):
        for _ in range(6):
            self.camera.start_record()
            self.camera.stop_record()
            for thread in self.camera.threads:
                thread.join(timeout=1)
        self.assertLessEqual(len(self.camera.threads), 2)

    def test_low_storage_and_write_errors_are_visible(self):
        with patch.object(web.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ValueError):
                self.camera.start_record()
        started = self.camera.start_record()
        self.camera.accept_frame(1033333, IDR)
        record = self.camera.record
        self.camera.frames = 29
        with patch.object(web.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
            self.camera.accept_frame(1066666, PFRAME)
        self.assertIsNone(self.camera.record)
        self.assertTrue(record["done"].wait(2))
        self.assertIn("Storage reserve", self.camera.record_warning)
        self.assertTrue((self.output / started["name"]).is_file())
        self.camera.start_record()
        self.camera.record["muxer"].stdin.close()

        class BadFile:
            def write(self, data):
                raise OSError("SD full")

            def close(self):
                pass

        self.camera.record["muxer"].stdin = BadFile()
        record = self.camera.record
        self.camera.accept_frame(1099999, IDR)
        self.assertTrue(record["done"].wait(2))
        self.assertIsNone(self.camera.record)
        self.assertIn("SD full", self.camera.record_warning)
        self.assertTrue(list(self.output.glob("*.part")))

    def test_slow_storage_cannot_block_capture_or_preview(self):
        entered, release = threading.Event(), threading.Event()
        self.camera.start_record()
        record = self.camera.record
        handle = record["muxer"].stdin

        class SlowFile:
            def write(self, data):
                entered.set()
                if not release.wait(2):
                    raise OSError("Test storage was not released")
                return handle.write(data)

            def flush(self):
                handle.flush()

            def fileno(self):
                return handle.fileno()

            def close(self):
                handle.close()

        record["muxer"].stdin = SlowFile()
        record["queue"].maxsize = 1
        try:
            self.camera.accept_frame(1033333, IDR)
            self.assertTrue(entered.wait(1))
            self.camera.accept_frame(1066666, PFRAME)
            self.camera.accept_frame(1099999, PFRAME)
            self.assertIsNone(self.camera.record)
            self.assertIn("Storage is too slow", self.camera.status()["warning"])
            self.assertEqual(self.camera.status()["recording"]["state"], "saving")
            self.camera.accept_frame(1133332, PFRAME)
            self.assertIsNone(self.camera.last_error)
        finally:
            release.set()
            self.assertTrue(record["done"].wait(2))
        self.assertEqual(self.camera.last_saved["frames"], 2)

    def test_photo_uses_hardware_jpeg_and_preserves_existing_file(self):
        jpeg = b"\xff\xd8jpeg\xff\xd9"
        packet = struct.pack("<4sIQ", b"GCJP", len(jpeg), 1234567) + jpeg
        client = photo_client(packet)
        with patch.object(web.socket, "socket", return_value=client), \
                patch.object(web.subprocess, "Popen", side_effect=AssertionError("No software JPEG")):
            photo = self.camera.photo()
            self.assertEqual((self.output / photo["name"]).read_bytes(), jpeg)
            self.assertEqual(photo["pts_us"], 1234567)
            client.connect.assert_called_with("/run/gc2093-photo.sock")
            self.camera._new_path = lambda *_: self.output / photo["name"]
            with self.assertRaises(FileExistsError):
                self.camera.photo()
            self.assertEqual((self.output / photo["name"]).read_bytes(), jpeg)
        self.camera.photo_lock.acquire()
        with self.assertRaises(ValueError):
            self.camera.photo()
        self.camera.photo_lock.release()

    def test_buffer_budget_and_stale_camera(self):
        buffer = web.FrameQueue()
        buffer.put_nowait((1, b"x" * (8 * 1024 * 1024)))
        with self.assertRaises(queue.Full):
            buffer.put_nowait((2, b"x"))
        self.assertEqual(len(buffer.get_nowait()[1]), 8 * 1024 * 1024)
        buffer.put_nowait((3, b"new"))
        self.camera.last_frame = time.monotonic() - 4
        with self.assertRaises(RuntimeError):
            self.camera.start_record()

    def test_photo_errors_are_visible_and_release_busy_lock(self):
        error = b"JPEG SendFrame failed"
        jpeg = b"\xff\xd8jpeg\xff\xd9"
        packets = [
            struct.pack("<4sIQ", b"BAD!", 5, 1) + b"hello",
            struct.pack("<4sIQ", b"GCJP", web.MAX_FRAME + 1, 1),
            struct.pack("<4sIQ", b"GCJP", len(jpeg), 0) + jpeg,
            struct.pack("<4sIQ", b"GCJP", len(jpeg), 1) + jpeg[:-1],
            struct.pack("<4sIQ", b"GCJP", 3, 1) + b"bad",
            struct.pack("<4sIQ", b"GCER", len(error), 0) + error,
        ]
        for packet in packets:
            with patch.object(web.socket, "socket", return_value=photo_client(packet)):
                with self.assertRaises((ValueError, RuntimeError, EOFError)):
                    self.camera.photo()
            self.assertFalse(self.camera.photo_lock.locked())
        client = photo_client(b"")
        client.makefile.side_effect = TimeoutError("Photo response timed out")
        with patch.object(web.socket, "socket", return_value=client):
            with self.assertRaises(TimeoutError):
                self.camera.photo()
        self.assertFalse(self.camera.photo_lock.locked())
        self.assertEqual(self.camera.files(), [])

    def test_selected_deletion_validates_whole_batch_and_reports_partial_failure(self):
        names = ["20261115-211234.jpg", "20261115-211235.mp4",
                 "video-2026-11-15T00-00-00Z-012345abcdef.h264",
                 "photo-20261115211234.jpg"]
        for name in names:
            (self.output / name).write_bytes(b"media")
        symlink = "20261115-211236.jpg"
        (self.output / symlink).symlink_to(self.output / names[0])
        for body in ({}, {"names": []}, {"names": [names[0], names[0]]},
                     {"names": [names[0], symlink]}, {"names": [names[0], "../secret"]},
                     {"names": [names[0] + ".part"]}, {"names": [123]}):
            with self.assertRaises(ValueError):
                self.camera.delete_files(body)
            self.assertTrue(all((self.output / name).is_file() for name in names))
        with self.assertRaises(FileNotFoundError):
            self.camera.delete_files({"names": [names[0], "20261115-211237.jpg"]})
        self.assertTrue((self.output / names[0]).is_file())
        unlink = Path.unlink

        def fail_second(path, *args, **kwargs):
            if path.name == names[1]:
                raise OSError("SD write failed")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fail_second):
            with self.assertRaises(web.MediaDeletionError) as result:
                self.camera.delete_files({"names": names[:2]})
        self.assertEqual(result.exception.deleted, [names[0]])
        self.assertTrue((self.output / names[1]).is_file())
        deleted = self.camera.delete_files({"names": names[1:]})
        self.assertEqual(deleted["deleted"], names[1:])
        self.assertGreater(deleted["storage"]["free_bytes"], 0)
        self.assertEqual(self.camera.files(), [])

    def test_file_listing_does_not_hide_files_after_first_hundred(self):
        for index in range(120):
            path = self.output / f"photo-20261115{index:06d}.jpg"
            path.write_bytes(b"media")
            os.utime(path, (index + 1, index + 1))
        self.assertEqual(len(self.camera.files()), 120)
        self.assertEqual(self.camera.files()[0]["name"], "photo-20261115000119.jpg")

    def test_deletion_protects_active_saving_and_clears_deleted_saved_status(self):
        started = self.camera.start_record()
        record = self.camera.record
        target = self.output / started["name"]
        target.write_bytes(b"external file")
        with self.assertRaises(ValueError):
            self.camera.delete_files({"names": [started["name"]]})
        self.camera.stop_record()
        self.camera.saving_record = record
        try:
            with self.assertRaises(ValueError):
                self.camera.delete_files({"names": [started["name"]]})
        finally:
            self.camera.saving_record = None
        self.assertEqual(target.read_bytes(), b"external file")
        self.camera.delete_files({"names": [started["name"]]})
        started = self.camera.start_record()
        self.camera.accept_frame(1033333, IDR)
        self.camera.stop_record()
        self.assertEqual(self.camera.last_saved["name"], started["name"])
        self.camera.delete_files({"names": [started["name"]]})
        self.assertIsNone(self.camera.status()["last_saved"])

    def test_forwarded_hosts_and_explicit_no_auth_keep_origin_checks(self):
        for token in ("test-session-token", None):
            with self.subTest(authenticated_mode=token is not None):
                server = web.CameraHTTPServer(
                    ("127.0.0.1", 0), self.camera, token, ["10.20.60.73:8080"])
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    def request(method, host, origin=None, cookie=False, control=True):
                        headers = {"Host": host}
                        if cookie:
                            headers["Cookie"] = "camera_session=test-session-token"
                        body = None
                        if method == "POST":
                            body = json.dumps({"command": "auto"})
                            headers["Content-Type"] = "application/json"
                            if control:
                                headers["X-Camera-Control"] = "1"
                            if origin:
                                headers["Origin"] = origin
                        connection = http.client.HTTPConnection(
                            "127.0.0.1", server.server_port, timeout=3)
                        connection.request(method, "/api/isp" if body else "/api/status", body, headers)
                        response = connection.getresponse()
                        response.read()
                        connection.close()
                        return response.status

                    host = "10.20.60.73:8080"
                    self.assertEqual(request("GET", host), 401 if token else 200)
                    self.assertEqual(request("GET", host, cookie=True), 200)
                    self.assertEqual(request("GET", "hostile.example", cookie=True), 403)
                    self.assertEqual(request("POST", host, "http://" + host, cookie=True), 200)
                    self.assertEqual(request("POST", host, "http://" + server.allowed_host,
                                             cookie=True), 403)
                    self.assertEqual(request("POST", host, "http://hostile.example",
                                             cookie=True), 403)
                    self.assertEqual(request("POST", host, "http://" + host,
                                             cookie=True, control=False), 403)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()

    def test_wildcard_accepts_only_destination_ip_or_explicit_forwarder(self):
        server = web.CameraHTTPServer(("0.0.0.0", 0), self.camera, None, ["10.20.60.73:8080"])
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            for destination in ("127.0.0.1", "127.0.0.2"):
                for host, expected in (
                    (f"{destination}:{server.server_port}", 200),
                    ("10.20.60.73:8080", 200),
                    ("hostile.example", 403),
                    (f"0.0.0.0:{server.server_port}", 403),
                    (f"192.168.2.9:{server.server_port}", 403),
                ):
                    connection = http.client.HTTPConnection(destination, server.server_port, timeout=3)
                    connection.request("GET", "/api/status", headers={"Host": host})
                    response = connection.getresponse()
                    response.read()
                    connection.close()
                    self.assertEqual(response.status, expected)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_main_serves_http_before_camera_initializes_and_after_start_failure(self):
        self.muxer_patch.stop()
        original_server = web.CameraHTTPServer
        servers, signals = [], {}
        name = "20261122-010203.jpg"
        (self.output / name).write_bytes(b"existing photo")

        def server_factory(address, camera, token, allowed_hosts):
            server = original_server(("127.0.0.1", 0), camera, token, allowed_hosts)
            servers.append(server)
            return server

        def request(method, path, body=None):
            server = servers[0]
            headers = {"Host": server.allowed_host}
            if body is not None:
                body = json.dumps(body)
                headers.update({"Content-Type": "application/json", "X-Camera-Control": "1"})
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            data = response.read()
            connection.close()
            return response.status, data

        def fail_start(camera):
            self.assertEqual(request("GET", "/")[0], 200)
            self.assertEqual(json.loads(request("GET", "/api/status")[1])["state"], "starting")
            camera.last_error = "Sensor initialization failed: no frames"
            camera.startup_complete = True
            camera.stop()
            raise RuntimeError(camera.last_error)

        def log_error(message, *args):
            if not message.startswith("Camera unavailable"):
                return
            status, data = request("GET", "/api/status")
            self.assertEqual(status, 200)
            result = json.loads(data)
            self.assertFalse(result["connected"])
            self.assertEqual(result["state"], "offline")
            self.assertIn("Sensor initialization", result["error"])
            self.assertIsNone(result["isp"])
            self.assertEqual(request("GET", "/")[0], 200)
            self.assertEqual(json.loads(request("GET", "/api/files")[1])["files"][0]["name"], name)
            self.assertEqual(request("GET", "/media/" + name), (200, b"existing photo"))
            for path in ("/api/record/start", "/api/photo", "/api/isp"):
                body = {"command": "auto"} if path == "/api/isp" else {}
                self.assertEqual(request("POST", path, body)[0], 503)
            self.assertEqual(request("GET", "/preview.mp4")[0], 503)
            self.assertEqual(request("POST", "/api/files/delete", {"names": [name]})[0], 200)
            signals[web.signal.SIGTERM](None, None)

        with patch.object(web.os, "geteuid", return_value=0), patch(
            "sys.argv", ["gc2093-web.py", "--no-auth", "--output", str(self.output)]
        ), patch.object(web, "CameraHTTPServer", side_effect=server_factory), patch.object(
            web.Camera, "start", fail_start
        ), patch.object(web.signal, "signal", side_effect=lambda number, handler: signals.update(
            {number: handler}
        )), patch.object(web.LOG, "error", side_effect=log_error):
            web.main()
        self.assertTrue(servers[0].camera.closing.is_set())

    def test_failed_start_records_error_and_closes_any_started_muxer(self):
        self.muxer_patch.stop()
        for missing in ("ffmpeg", "camera program"):
            with self.subTest(missing=missing):
                camera = web.Camera("unused", "unused", self.output)
                muxer = MagicMock()
                muxer.poll.return_value = None
                error = FileNotFoundError("Missing " + missing)
                effects = [error] if missing == "ffmpeg" else [muxer, error]
                with patch.object(web.subprocess, "Popen", side_effect=effects):
                    with self.assertRaises(FileNotFoundError):
                        camera.start()
                self.assertTrue(camera.closing.is_set())
                self.assertTrue(camera.startup_complete)
                self.assertEqual(camera.status()["state"], "offline")
                self.assertEqual(camera.status()["error"], str(error))
                if missing != "ffmpeg":
                    muxer.terminate.assert_called_once()

    @unittest.skipUnless(shutil.which("mformat") and shutil.which("mcopy"),
                         "mtools are needed for rebuilt boot packaging regression")
    def test_image_packager_replaces_boot_with_rebuilt_sdk_payload(self):
        self.muxer_patch.stop()
        source = Path(__file__).with_name("package-auo620-test.sh").read_text()
        snippet = '    boot_fit='
        snippet += source.split(snippet, 1)[1].split(
            '\n    mcopy -o -i "$staged_image@@$boot_offset" "$sdk/install/soc_sg2002_licheervnano_sd/fip.bin"', 1)[0]
        boot = self.output / "install/soc_sg2002_licheervnano_sd/rawimages/boot.sd"
        boot.parent.mkdir(parents=True)
        payload = b"rebuilt kernel and active-high device tree"
        raw_fit = struct.pack(">10I", 0xd00dfeed, 80 + len(payload),
                              56, 80, 40, 17, 16, 0, len(payload), 24) + b"\0" * 40 + payload
        boot.write_bytes(raw_fit)
        container = boot.parent.parent / "boot.sd"
        container.write_bytes(b"CIMG" + b"\0" * 124 + raw_fit)
        old = self.output / "old-boot.sd"
        old.write_bytes(b"old kernel")
        image = self.output / "test.img"
        with image.open("wb") as handle:
            handle.write(b"P" * 512)
            handle.truncate(512 + 4 * 1024 * 1024)
        web.subprocess.run(["mformat", "-i", str(image) + "@@512", "-T", "8192", "::"],
                           check=True, capture_output=True, timeout=5)
        web.subprocess.run(["mcopy", "-i", str(image) + "@@512", str(old), "::boot.sd"],
                           check=True, capture_output=True, timeout=5)
        prefix = (f'sdk="{self.output}"\nwork="{self.output}"\n'
                  f'staged_image="{image}"\nboot_offset=512\n')
        result = web.subprocess.run(
            ["bash", "-c", "set -euo pipefail\n" + prefix + snippet],
            capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.output / "boot-readback.sd").read_bytes(), boot.read_bytes())
        with image.open("rb") as handle:
            self.assertEqual(handle.read(512), b"P" * 512)
        boot.write_bytes(container.read_bytes())
        result = web.subprocess.run(
            ["bash", "-c", "set -euo pipefail\n" + prefix + snippet],
            capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires raw FIT", result.stderr)
        self.assertEqual((self.output / "boot-readback.sd").read_bytes(), raw_fit)
        boot.unlink()
        result = web.subprocess.run(
            ["bash", "-c", "set -euo pipefail\n" + prefix + snippet],
            capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("debugfs") and
                         Path("/usr/share/zoneinfo/Asia/Shanghai").is_file(),
                         "ext4 tools and zoneinfo are needed for timezone packaging regression")
    def test_image_packager_changes_utc_base_to_utc_plus_eight(self):
        self.muxer_patch.stop()
        source = Path(__file__).with_name("package-auo620-test.sh").read_text()
        snippet = "timezone=Asia/Shanghai\n" + source.split("\ntimezone=Asia/Shanghai\n", 1)[1].split(
            '\nif [[ -n "$ssh_keys" ]]; then', 1)[0]
        tree = self.output / "tree"
        (tree / "etc").mkdir(parents=True)
        for zone in ("Asia/Shanghai", "Etc/UTC"):
            destination = tree / "usr/share/zoneinfo" / zone
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile("/usr/share/zoneinfo/" + zone, destination)
        (tree / "etc/timezone").write_text("Etc/UTC\n")
        (tree / "etc/localtime").symlink_to("../usr/share/zoneinfo/Etc/UTC")
        rootfs = self.output / "rootfs.ext4"
        with rootfs.open("wb") as handle:
            handle.truncate(8 * 1024 * 1024)
        web.subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(tree), str(rootfs)],
                           check=True, capture_output=True, timeout=5)
        prefix = f'rootfs="{rootfs}"\nwork="{self.output}"\n'
        web.subprocess.run(["bash", "-c", "set -euo pipefail\n" + prefix + snippet],
                           check=True, capture_output=True, text=True, timeout=10)
        self.assertEqual((self.output / "timezone-readback").read_text(), "Asia/Shanghai\n")
        info = web.subprocess.check_output(
            ["debugfs", "-R", "stat /etc/localtime", str(rootfs)], text=True)
        target = re.search(r'Fast link dest: "(.*?)"', info).group(1)
        resolved = os.path.normpath("/etc/" + target)
        localtime = self.output / "localtime-readback"
        web.subprocess.run(["debugfs", "-R", f"dump {resolved} {localtime}", str(rootfs)],
                           check=True, capture_output=True, timeout=5)
        hour = web.subprocess.check_output(
            [sys.executable, "-c", "import time; time.tzset(); print(time.localtime(0).tm_hour)"],
            env=dict(os.environ, TZ=":" + str(localtime)), text=True)
        self.assertEqual(hour.strip(), "8")
        web.subprocess.run(["e2fsck", "-fn", str(rootfs)], check=True,
                           capture_output=True, timeout=5)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("debugfs"),
                         "ext4 tools are needed for SSH image injection regression")
    def test_image_packager_installs_only_opt_in_public_keys_with_restricted_modes(self):
        self.muxer_patch.stop()
        source = Path(__file__).with_name("package-auo620-test.sh").read_text()
        blocks = source.split('if [[ -n "$ssh_keys" ]]; then')[1:]
        snippet = "\n".join('if [[ -n "$ssh_keys" ]]; then' + block.split("\nfi", 1)[0] + "\nfi"
                            for block in blocks)
        rootfs = self.output / "rootfs.ext4"
        with rootfs.open("wb") as handle:
            handle.truncate(8 * 1024 * 1024)
        web.subprocess.run(["mkfs.ext4", "-q", "-F", str(rootfs)], check=True, timeout=5)
        web.subprocess.run(["debugfs", "-w", "-R", "mkdir /root", str(rootfs)],
                           check=True, capture_output=True, timeout=5)
        key = self.output / "public key.pub"
        key_type = b"ssh-ed25519"
        blob = struct.pack(">I", len(key_type)) + key_type + struct.pack(">I", 32) + b"k" * 32
        key.write_text("ssh-ed25519 " + base64.b64encode(blob).decode() + " test-only\n")
        prefix = f'rootfs="{rootfs}"\nwork="{self.output}"\n'
        result = web.subprocess.run(
            ["bash", "-c", "set -eu\n" + prefix + f'ssh_keys="{key}"\n' + snippet],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.output / "ssh-keys-readback").read_bytes(), key.read_bytes())
        self.assertIn("Mode:  0700", result.stdout)
        self.assertIn("Mode:  0600", result.stdout)
        web.subprocess.run(["e2fsck", "-fn", str(rootfs)], check=True,
                           capture_output=True, timeout=5)
        key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\ninvalid\n")
        result = web.subprocess.run(
            ["bash", "-c", "set -eu\n" + prefix + f'ssh_keys="{key}"\n' + snippet],
            capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("never private keys", result.stderr)
        result = web.subprocess.run(
            ["bash", "-c", "set -eu\nssh_keys=''\n" + snippet],
            capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed for offline UI regression")
    def test_offline_ui_disables_camera_controls_without_disabling_file_tools(self):
        self.muxer_patch.stop()
        html = Path(__file__).with_name("gc2093-web.html").read_text()
        refresh = "async function refresh()" + html.split("async function refresh()", 1)[1].split(
            "async function files()", 1)[0]
        button = "function updateRecordButton()" + html.split("function updateRecordButton()", 1)[1].split(
            "function syncControlHeight()", 1)[0]
        script = """
const assert = require("node:assert/strict");
const elements = new Map();
const $ = id => {
  if (!elements.has(id)) elements.set(id, {disabled: false, textContent: "", hidden: false});
  return elements.get(id);
};
const manualSliders = ["exposure", "again", "dgain", "ispGain"];
const sliders = [...manualSliders, "sharpen", "presharpen", "ynr"];
let latest = null, refreshSequence = 0, storage = null, ispPending = 0, recordPending = false;
let photoPending = false, previewController = null, previewClock = null, stopped = 0;
let noticeKind = "operation", observedSavedName, observedWarning;
const editing = new Set();
const stopPreview = () => { stopped++; previewController = null; };
const notice = (text, error, kind = "operation") => { $("notice").textContent = text; noticeKind = kind; };
const setSlider = () => {};
const savedText = () => "";
const updateStorage = () => {};
let result = {connected: false, state: "offline", error: "Sensor initialization failed", isp: null};
const api = async () => result;
""" + button + refresh + """
(async () => {
  previewController = {signal: {aborted: false}};
  await refresh();
  for (const id of [...sliders, "reset", "auto", "record", "photo"]) assert.equal($(id).disabled, true);
  for (const id of ["refreshFiles", "deleteFiles"]) assert.equal($(id).disabled, false);
  assert.equal(stopped, 1);
  assert.match($("cameraState").textContent, /相机未连接/);
  assert.match($("notice").textContent, /Sensor initialization failed/);
  result = {connected: true, state: "online", fps: 30, frames: 100, gaps: 0,
    recording: null, last_saved: null, warning: null,
    isp: {mode: "auto", actual: {luma: 50}, sharpen: {}, presharpen: {}, ynr: {}}};
  await refresh();
  for (const id of [...sliders, "reset", "auto", "record", "photo"]) assert.equal($(id).disabled, false);
  assert.equal($("cameraState").hidden, true);
  assert.equal($("notice").textContent, "");
  photoPending = true;
  await refresh();
  assert.equal($("photo").disabled, true);
  ispPending = 1;
  await refresh();
  assert.equal($("exposure").disabled, false);
  assert.equal($("auto").disabled, true);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        web.subprocess.run(["node", "-"], input=script, text=True, check=True, timeout=5)

    def test_init_start_skips_non_camera_images_and_reports_start_failure(self):
        self.muxer_patch.stop()
        source = Path(__file__).resolve().parents[2] / (
            "buildroot/board/cvitek/SG200X/overlay/etc/init.d/S99gc2093-web")
        start = "start() {" + source.read_text().split("start() {", 1)[1].split("stop() {", 1)[0]
        runner = self.output / "runner"
        log = self.output / "startup.log"
        pidfile = self.output / "pid"
        daemon_path = self.output / "start-stop-daemon"
        for mode in ("absent", "ready", "failed"):
            with self.subTest(mode=mode):
                if pidfile.exists():
                    pidfile.unlink()
                if mode != "absent":
                    runner.write_text("#!/bin/sh\n")
                    runner.chmod(0o755)
                daemon = (
                    'touch "$PIDFILE"; printf "Camera Web ready: test\\n" > "$LOGFILE"'
                    if mode == "ready" else ":")
                daemon_path.write_text("#!/bin/sh\n" + daemon + "\n")
                daemon_path.chmod(0o755)
                script = (
                    f"RUNNER='{runner}'\nexport LOGFILE='{log}'\nexport PIDFILE='{pidfile}'\n"
                    f"PATH='{self.output}':$PATH\npid=123\n"
                    "is_running() { [ -f \"$PIDFILE\" ]; }\n"
                    "sleep() { :; }\n"
                    + start + "\nstart\n")
                result = web.subprocess.run(
                    ["sh", "-c", script], text=True, capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 1 if mode == "failed" else 0)
                self.assertIn({"absent": "not installed", "ready": "started", "failed": "failed"}[mode],
                              result.stdout + result.stderr)

    def test_module_loader_preserves_other_sensor_clock_and_reset_behavior(self):
        self.muxer_patch.stop()
        source = Path(__file__).resolve().parents[2] / (
            "buildroot/board/cvitek/SG200X/overlay/mnt/system/ko/loadsystemko.sh")
        block = "if [ -r /etc/gc2093-photo.ini ]; then" + source.read_text().split(
            "if [ -r /etc/gc2093-photo.ini ]; then", 1)[1].split("fi", 1)[0] + "fi"
        config = self.output / "sensor.ini"
        block = block.replace("/etc/gc2093-photo.ini", str(config))
        for camera in (False, True):
            with self.subTest(camera=camera):
                if camera:
                    config.write_text("[sensor]\n")
                script = 'insmod() { printf "%s\\n" "$*"; }\n' + block
                result = web.subprocess.run(
                    ["sh", "-c", script], capture_output=True, text=True, check=True, timeout=5)
                expected = "/mnt/system/ko/soph_mipi_rx.ko"
                if camera:
                    expected += " external_sensor_clock=1 skip_sensor_reset=1"
                self.assertEqual(result.stdout.strip(), expected)

    def test_http_access_control_commands_and_downloads(self):
        server = web.CameraHTTPServer(("127.0.0.1", 0), self.camera, "test-session-token")
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            def request(method, path, body=None, authenticated=True, extra=None):
                headers = {"Host": server.allowed_host}
                if authenticated:
                    headers["Cookie"] = "camera_session=test-session-token"
                if body is not None:
                    headers.update({"Content-Type": "application/json", "X-Camera-Control": "1"})
                    body = json.dumps(body)
                headers.update(extra or {})
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                connection.request(method, path, body, headers)
                response = connection.getresponse()
                data = response.read()
                result = response.status, data, dict(response.getheaders())
                connection.close()
                return result

            self.assertEqual(request("GET", "/", authenticated=False)[0], 401)
            status, _, headers = request("GET", "/?token=test-session-token", authenticated=False)
            self.assertEqual(status, 303)
            self.assertIn("HttpOnly", headers["Set-Cookie"])
            self.assertIn("SameSite=Strict", headers["Set-Cookie"])
            self.assertEqual(request("GET", "/?token=wrong")[0], 403)
            self.assertEqual(request("GET", "/", extra={"Host": "hostile.example"})[0], 403)
            self.assertEqual(request("GET", "/")[0], 200)
            self.assertEqual(request("GET", "/api/status")[0], 200)
            self.assertEqual(request("GET", "/api/preview-clock")[0], 503)
            self.camera.mux_pts.append(1000000)
            self.camera.publish_preview(fragment(0, True), b"payload")
            clock_status, clock_body, _ = request("GET", "/api/preview-clock")
            self.assertEqual(clock_status, 200)
            self.assertEqual(json.loads(clock_body)["frame"]["pts_ms"], 1000)
            self.assertEqual(request("POST", "/api/isp", {"command": "auto"},
                                     extra={"Origin": "http://hostile.example"})[0], 403)
            self.assertEqual(request("POST", "/api/isp", {"command": "auto"},
                                     extra={"X-Camera-Control": ""})[0], 403)
            self.assertEqual(request("POST", "/api/isp", {"command": "sharpen", "values": [256]})[0], 400)
            self.assertEqual(request("POST", "/api/isp", {"command": "auto"})[0], 200)
            self.assertEqual(request("GET", "/media/../../etc/passwd")[0], 404)
            name = "20261115-211234.jpg"
            target = self.output / name
            target.symlink_to("/etc/passwd")
            self.assertEqual(request("GET", "/media/" + name)[0], 404)
            target.unlink()
            target.write_bytes(b"test-jpeg")
            self.assertEqual(request("GET", "/media/" + name)[:2], (200, b"test-jpeg"))
            self.assertTrue(request("GET", "/media/" + name + "?view=1")[2]["Content-Disposition"].startswith("inline;"))
            for legacy in ("photo-2026-11-15T00-00-00Z-012345abcdef.jpg",
                           "video-20261115211235.mp4",
                           "video-2026-11-15T00-00-00Z-012345abcdef.h264"):
                (self.output / legacy).write_bytes(b"legacy-media")
                self.assertEqual(request("GET", "/media/" + legacy)[:2], (200, b"legacy-media"))
            mp4 = "20261115-211235.mp4"
            (self.output / mp4).write_bytes(b"test-mp4")
            self.assertEqual(request("GET", "/media/" + mp4)[2]["Content-Type"], "video/mp4")
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4]}, authenticated=False)[0], 401)
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4]},
                                     extra={"Origin": "http://hostile.example"})[0], 403)
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4]},
                                     extra={"X-Camera-Control": ""})[0], 403)
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4, name + ".part"]})[0], 400)
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4]})[0], 200)
            self.assertTrue(target.is_file())
            self.assertEqual(request("POST", "/api/files/delete", {"names": [mp4]})[0], 404)
            self.assertEqual(request("POST", "/api/record/start", {})[0], 200)
            body = json.loads(request("GET", "/api/files")[1])
            self.assertEqual(body["files"], self.camera.files())
            self.assertEqual(body["storage"]["path"], str(self.output))
            self.assertEqual(body["storage"]["reserve_bytes"], web.RESERVE)
            self.assertEqual(request("POST", "/api/record/stop", {})[0], 200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    logging.basicConfig(level=logging.CRITICAL)
    unittest.main()

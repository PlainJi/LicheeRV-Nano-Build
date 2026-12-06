#!/usr/bin/env python3
"""Local camera UI: hardware H.264, copy-only browser remux, and live ISP control."""

import argparse
from collections import deque
import configparser
from datetime import datetime, timedelta, timezone
import errno
import hmac
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import logging
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import signal
import socket
import stat
import struct
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit


LOG = logging.getLogger("camera")
CONTROL_PATH = "/run/gc2093-control.sock"
MAX_FRAME = 4 * 1024 * 1024
RESERVE = 32 * 1024 * 1024
MEDIA_STAMP = r"(?:[0-9]{14}|[0-9TZ-]+-[0-9a-f]{12})"
MEDIA_NAME = re.compile(
    rf"(?:[0-9]{{8}}-[0-9]{{6}}\.(?:jpg|mp4|h264)|"
    rf"photo-{MEDIA_STAMP}\.jpg|video-{MEDIA_STAMP}\.(?:mp4|h264))"
)
MEDIA_TIMEZONE = timezone(timedelta(hours=8))
CAMERA_PROFILES = {
    "gc2093": {"model": "GC2093", "again_max": 74976, "dgain_max": 10240, "fps": 30},
    "os04a10": {"model": "OS04A10", "again_max": 68200, "dgain_max": 16373, "fps": 24},
}


def camera_model(config):
    ini = configparser.ConfigParser()
    with Path(config).open() as source:
        ini.read_file(source)
    sensors = {
        "GCORE_GC2093_MIPI_2M_30FPS_10BIT": "gc2093",
        "OV_OS04A10_MIPI_4M_1440P_30FPS_12BIT": "os04a10",
    }
    name = ini.get("sensor", "name")
    if name not in sensors:
        raise ValueError("Unsupported camera sensor: " + name)
    return sensors[name]


class MediaDeletionError(OSError):
    def __init__(self, name, deleted, error):
        super().__init__(f"Deletion failed for {name}; already deleted {len(deleted)} file(s): {error}")
        self.deleted = deleted


class FrameQueue(queue.Queue):
    def __init__(self):
        super().__init__(maxsize=90)
        self.bytes = 0

    @staticmethod
    def size(item):
        return len(item[-1] if isinstance(item, tuple) else item)

    def _put(self, item):
        if self.bytes + self.size(item) > 8 * 1024 * 1024:
            raise queue.Full
        super()._put(item)
        self.bytes += self.size(item)

    def _get(self):
        item = super()._get()
        self.bytes -= self.size(item)
        return item


def read_exact(stream, length):
    if not length:
        return b""
    chunk = stream.read(min(length, 65536))
    if not chunk:
        raise EOFError("Camera/FFmpeg output ended")
    if len(chunk) == length:
        return chunk
    data = bytearray(chunk)
    while len(data) < length:
        chunk = stream.read(min(length - len(data), 65536))
        if not chunk:
            raise EOFError("Camera/FFmpeg output ended")
        data.extend(chunk)
    return bytes(data)


def read_frame(stream):
    header = read_exact(stream, 16)
    magic, size, pts = struct.unpack("<4sIQ", header)
    if magic != b"GC29" or not 0 < size <= MAX_FRAME:
        raise ValueError("Invalid hardware frame header")
    return pts, read_exact(stream, size)


def nal_units(data):
    markers = list(re.finditer(b"\x00\x00(?:\x00)?\x01", data))
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(data)
        if marker.end() < end:
            yield data[marker.end()] & 31, data[marker.start():end]


def read_box(stream):
    header = read_exact(stream, 8)
    size, kind = struct.unpack(">I4s", header)
    if size == 1:
        header += read_exact(stream, 8)
        size = struct.unpack(">Q", header[8:])[0]
    if not len(header) <= size <= 8 * 1024 * 1024:
        raise ValueError("Invalid preview MP4 box")
    return kind, header + read_exact(stream, size - len(header))


def mp4_children(data):
    offset = 0
    while offset < len(data):
        if len(data) - offset < 8:
            raise ValueError("Truncated MP4 child box")
        size, kind = struct.unpack_from(">I4s", data, offset)
        header = 8
        if size == 1:
            if len(data) - offset < 16:
                raise ValueError("Truncated extended MP4 box")
            size, header = struct.unpack_from(">Q", data, offset + 8)[0], 16
        if size < header or offset + size > len(data):
            raise ValueError("Invalid MP4 child size")
        yield kind, data[offset + header:offset + size]
        offset += size


def preview_sample(moof):
    """Read the single H.264 sample's sync flag and decode time, not byte patterns."""
    try:
        roots = list(mp4_children(moof))
        if len(roots) != 1 or roots[0][0] != b"moof":
            raise ValueError("Expected preview moof")
        tracks = [body for kind, body in mp4_children(roots[0][1]) if kind == b"traf"]
        if len(tracks) != 1:
            raise ValueError("Expected one preview video track")
        children = dict(mp4_children(tracks[0]))
        tfhd, tfdt, trun = (children[name] for name in (b"tfhd", b"tfdt", b"trun"))
        flags = struct.unpack_from(">I", tfhd)[0] & 0xffffff
        position = 8
        for flag, size in ((1, 8), (2, 4), (8, 4), (16, 4)):
            if flags & flag:
                position += size
        sample_flags = struct.unpack_from(">I", tfhd, position)[0] if flags & 32 else None
        if tfdt[0] not in (0, 1):
            raise ValueError("Unsupported MP4 decode time version")
        decode_time = struct.unpack_from(">Q" if tfdt[0] else ">I", tfdt, 4)[0]
        flags, count = struct.unpack_from(">II", trun)
        flags &= 0xffffff
        if count != 1:
            raise ValueError("Preview muxer must emit exactly one frame per fragment")
        position = 8 + (4 if flags & 1 else 0)
        if flags & 4:
            sample_flags = struct.unpack_from(">I", trun, position)[0]
            position += 4
        position += (4 if flags & 0x100 else 0) + (4 if flags & 0x200 else 0)
        if flags & 0x400:
            sample_flags = struct.unpack_from(">I", trun, position)[0]
        if sample_flags is None:
            raise ValueError("Preview sample has no explicit sync flags")
        return not bool(sample_flags & 0x10000), decode_time / 90000
    except (struct.error, IndexError, KeyError) as error:
        raise ValueError("Incomplete preview sample metadata") from error


def parse_isp(text):
    lines = text.splitlines()
    actual = dict(re.findall(r"\b([A-Za-z_]\w*)=(\d+)", lines[0]))
    result = {
        "mode": "auto" if "mode=auto" in lines[0] else "manual",
        "actual": {key: int(value) for key, value in actual.items()},
    }
    for line in lines[1:]:
        name, _, _ = line.partition(":")
        fields = {key: int(value) for key, value in re.findall(r"\b([A-Za-z_]\w*)=(\d+)", line)}
        endpoints = re.search(r"auto_endpoints=(\d+)\.\.(\d+)", line)
        if endpoints:
            fields["auto_low"], fields["auto_high"] = map(int, endpoints.groups())
        result[name] = fields
    return result


def isp_command(body, model="gc2093"):
    if not isinstance(body, dict) or set(body) - {"command", "values"}:
        raise ValueError("Invalid ISP request")
    command, values = body.get("command"), body.get("values", [])
    ranges = {
        "status": [], "auto": [], "reset": [],
        "manual": [(10, 33000), (1024, CAMERA_PROFILES[model]["again_max"]),
                   (1024, CAMERA_PROFILES[model]["dgain_max"]), (1024, 32767)],
        "sharpen": [(0, 255)], "presharpen": [(0, 255)], "ynr": [(0, 255)],
    }
    if not isinstance(command, str) or command not in ranges or not isinstance(values, list):
        raise ValueError("Unknown ISP command")
    limits = ranges[command]
    if len(values) != len(limits) or any(
        type(value) is not int or not low <= value <= high
        for value, (low, high) in zip(values, limits)
    ):
        raise ValueError("ISP value outside supported range")
    return " ".join([command, *map(str, values)])


class Camera:
    def __init__(self, program, config, output, ffmpeg="ffmpeg", model="gc2093"):
        self.program, self.config, self.output = str(program), str(config), Path(output)
        self.model = model
        self.ffmpeg = ffmpeg
        self.condition = threading.Condition(threading.RLock())
        self.control_lock = threading.Lock()
        self.photo_lock = threading.Lock()
        self.media_lock = threading.Lock()
        self.closing = threading.Event()
        self.process = self.muxer = None
        self.threads = []
        self.initialization = b""
        self.fragments = deque()
        self.fragment_bytes = 0
        self.bootstrap_sequence = None
        self.mux_pts = deque()
        self.preview_clock = None
        self.sequence = 0
        self.codec = ""
        self.gop = []
        self.gop_bytes = 0
        self.headers = {}
        self.last_frame = 0
        self.first_pts = self.last_pts = None
        self.frames = self.gaps = 0
        self.record = None
        self.saving_record = None
        self.last_saved = None
        self.last_error = None
        self.startup_complete = False
        self.record_warning = None
        self.preview_queue = FrameQueue()
        self.frame_queue = FrameQueue()

    def _thread(self, function, *args):
        thread = threading.Thread(target=function, args=args, daemon=True)
        with self.condition:
            self.threads[:] = [item for item in self.threads if item.is_alive()]
            self.threads.append(thread)
            thread.start()

    def _fail(self, error):
        if not self.closing.is_set():
            LOG.error("%s", error)
            with self.condition:
                self.last_error = str(error)
                self.condition.notify_all()

    def _logs(self, name, stream):
        with stream:
            for line in iter(stream.readline, b""):
                LOG.info("%s: %s", name, line.decode(errors="replace").rstrip())

    def start(self):
        self.output.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            self.muxer = subprocess.Popen([
                self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostdin",
                "-fflags", "+genpts",
                "-probesize", "32768", "-analyzeduration", "0",
                "-framerate", str(CAMERA_PROFILES[self.model]["fps"]),
                "-raw_packet_size", "256", "-f", "h264", "-i", "pipe:0",
                "-map", "0:v:0", "-c:v", "copy", "-an",
                "-movflags", "empty_moov+default_base_moof+frag_every_frame+skip_trailer",
                "-video_track_timescale", "90000",
                "-flush_packets", "1", "-f", "mp4", "pipe:1",
            ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            self.process = subprocess.Popen(
                [self.program, "--gc2093-service", self.config],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
            )
            self._thread(self._logs, "ISP", self.process.stderr)
            self._thread(self._logs, "remux", self.muxer.stderr)
            self._thread(self._preview)
            self._thread(self._feed_preview)
            self._thread(self._process_frames)
            self._thread(self._frames)
            with self.condition:
                ready = self.condition.wait_for(
                    lambda: self.fragments or self.last_error, timeout=20
                )
                if not ready or self.last_error:
                    raise RuntimeError(self.last_error or "Camera preview startup timed out")
        except (OSError, RuntimeError) as error:
            self._fail(error)
            self.stop()
            raise
        finally:
            self.startup_complete = True

    def _frames(self):
        try:
            while not self.closing.is_set():
                pts, data = read_frame(self.process.stdout)
                self.frame_queue.put_nowait((pts, data))
        except queue.Full:
            self._fail("Recording processing stalled; bounded hardware frame queue exhausted")
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            self._fail(error)

    def _process_frames(self):
        try:
            while not self.closing.is_set():
                try:
                    pts, data = self.frame_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                self.accept_frame(pts, data)
                self.preview_queue.put_nowait((pts, data))
        except queue.Full:
            self._fail("Preview remux is not keeping up; bounded input queue exhausted")
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            self._fail(error)

    def _feed_preview(self):
        try:
            while not self.closing.is_set():
                try:
                    pts, data = self.preview_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                with self.condition:
                    if len(self.mux_pts) >= 120:
                        raise RuntimeError("Preview muxer timestamp queue exhausted")
                    self.mux_pts.append(pts)
                view = memoryview(data)
                while view:
                    written = self.muxer.stdin.write(view)
                    if not written:
                        raise BrokenPipeError("Preview remux input closed")
                    view = view[written:]
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            self._fail(error)
        finally:
            try:
                self.muxer.stdin.close()
            except OSError as error:
                self._fail(error)

    def accept_frame(self, pts, data):
        units = list(nal_units(data))
        keyframe = any(kind == 5 for kind, _ in units)
        with self.condition:
            if self.last_pts is not None and pts <= self.last_pts:
                raise ValueError("Non-increasing camera timestamp")
            if self.last_pts is not None and pts - self.last_pts > 50000:
                self.gaps += 1
            if self.first_pts is None:
                self.first_pts = pts
            self.last_pts, self.last_frame = pts, time.monotonic()
            self.frames += 1
            for kind, unit in units:
                if kind in (7, 8):
                    self.headers[kind] = unit
            if keyframe:
                present = {kind for kind, _ in units}
                prefix = b"".join(self.headers[kind] for kind in (7, 8)
                                  if kind not in present and kind in self.headers)
                self.gop = [prefix + data]
                self.gop_bytes = len(self.gop[0])
            elif self.gop:
                self.gop.append(data)
                self.gop_bytes += len(data)
            if self.gop_bytes > 8 * 1024 * 1024 or len(self.gop) > 90:
                raise RuntimeError("Camera did not provide a bounded keyframe interval")
            if self.record:
                record = self.record
                if self.frames % 30 == 0 and shutil.disk_usage(self.output).free < RESERVE:
                    self._request_record_stop("Storage reserve reached; recording stopped")
                elif time.monotonic() - record["requested_at"] >= 3600:
                    self._request_record_stop("One-hour recording limit reached")
                elif not record["queued"] and not keyframe:
                    if time.monotonic() - record["requested_at"] > 3:
                        self._request_record_stop("No keyframe received; recording cancelled")
                else:
                    try:
                        packet = self.gop[0] if not record["queued"] else data
                        record["queue"].put_nowait((pts, packet))
                        record["queued"] += 1
                    except queue.Full:
                        self._request_record_stop(
                            "Storage is too slow; recording stopped without interrupting preview")

    def _preview(self):
        pending = b""
        try:
            while not self.closing.is_set():
                kind, box = read_box(self.muxer.stdout)
                with self.condition:
                    if kind in (b"ftyp", b"moov"):
                        self.initialization += box
                        if kind == b"moov":
                            position = box.find(b"avcC")
                            if position < 0 or position + 8 > len(box):
                                raise ValueError("Preview MP4 has no AVC configuration")
                            self.codec = "avc1." + box[position + 5:position + 8].hex()
                    elif kind == b"moof":
                        pending = box
                    elif kind == b"mdat" and pending:
                        self.publish_preview(pending, box)
                        pending = b""
        except (OSError, EOFError, ValueError, RuntimeError) as error:
            self._fail(error)

    def publish_preview(self, moof, mdat):
        keyframe, media_time = preview_sample(moof)
        with self.condition:
            if not self.mux_pts:
                raise RuntimeError("Preview frame has no corresponding hardware timestamp")
            pts = self.mux_pts.popleft()
            self.sequence += 1
            if keyframe:
                self.bootstrap_sequence = self.sequence
            fragment = moof + mdat
            self.fragments.append((self.sequence, fragment))
            self.fragment_bytes += len(fragment)
            while len(self.fragments) > 90 or self.fragment_bytes > 8 * 1024 * 1024:
                self.fragment_bytes -= len(self.fragments.popleft()[1])
            if not self.fragments or self.bootstrap_sequence is None or self.bootstrap_sequence < self.fragments[0][0]:
                raise RuntimeError("Preview keyframe is outside the bounded history")
            self.preview_clock = {
                "media_time": media_time, "pts_ms": pts / 1000,
                "ready_ms": time.monotonic() * 1000,
            }
            self.condition.notify_all()

    def clock(self):
        with self.condition:
            self._healthy()
            if not self.preview_clock or time.monotonic() * 1000 - self.preview_clock["ready_ms"] > 3000:
                raise RuntimeError("Preview timestamps are stale")
            return {
                "frame": dict(self.preview_clock), "server_ms": time.monotonic() * 1000,
                "input_queue": self.frame_queue.qsize(), "remux_queue": self.preview_queue.qsize(),
            }

    def control(self, command):
        with self.condition:
            self._healthy()
        with self.control_lock, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
            client.settimeout(3)
            client.bind("\0gc2093-web-" + secrets.token_hex(12))
            client.connect(CONTROL_PATH)
            client.send(command.encode("ascii"))
            response = client.recv(4096).decode("ascii")
            if not response.startswith("OK "):
                raise RuntimeError(response)
            return response

    def _healthy(self):
        if self.closing.is_set() or self.last_error or not self.last_frame or time.monotonic() - self.last_frame > 3:
            raise RuntimeError(self.last_error or "Camera frames are stale")

    def status(self):
        with self.condition:
            record = self.record or self.saving_record
            result = {
                "sensor": CAMERA_PROFILES[self.model],
                "connected": False, "state": "starting", "error": None, "isp": None,
                "frames": self.frames, "gaps": self.gaps, "codec": self.codec,
                "fps": ((self.frames - 1) * 1e6 / (self.last_pts - self.first_pts)
                        if self.frames > 1 else 0),
                "recording": None if not record else {
                    "name": record["name"], "frames": record["frames"],
                    "seconds": time.monotonic() - record["requested_at"],
                    "state": ("saving" if self.saving_record else
                              "recording" if record["queued"] else "waiting-keyframe"),
                },
                "last_saved": self.last_saved, "warning": self.record_warning,
                "free_bytes": shutil.disk_usage(self.output).free,
            }
        try:
            with self.condition:
                self._healthy()
            result["isp"] = parse_isp(self.control("status"))
        except (OSError, RuntimeError) as error:
            result["state"] = "offline" if self.startup_complete or self.last_error else "starting"
            result["error"] = str(error)
        else:
            result.update(connected=True, state="online")
        return result

    def _new_path(self, extension):
        stamp = datetime.now(MEDIA_TIMEZONE).strftime("%Y%m%d-%H%M%S")
        path = self.output / f"{stamp}.{extension}"
        if path.exists() or path.is_symlink():
            raise FileExistsError("A media file already exists for this second; try again next second")
        return path

    def start_record(self):
        with self.condition:
            self._healthy()
            if self.record or self.saving_record:
                raise ValueError("Recording is already active or still being saved")
            if shutil.disk_usage(self.output).free < RESERVE + 8 * 1024 * 1024:
                raise ValueError("Insufficient storage; keep at least 40 MiB free")
            path = self._new_path("mp4")
            part = path.with_suffix(".mp4.part")
            handle = part.open("xb", buffering=0)
            try:
                # Inherit the exclusively created file, not a pathname FFmpeg could overwrite.
                muxer = subprocess.Popen([
                    self.ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
                    "-fflags", "+genpts", "-probesize", "32768", "-analyzeduration", "0",
                    "-framerate", str(CAMERA_PROFILES[self.model]["fps"]),
                    "-raw_packet_size", "256", "-f", "h264", "-i", "pipe:0",
                    "-map", "0:v:0", "-c:v", "copy", "-an", "-video_track_timescale", "90000",
                    "-f", "mp4", f"/proc/self/fd/{handle.fileno()}",
                ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    pass_fds=(handle.fileno(),), bufsize=0)
            except OSError:
                handle.close()
                part.unlink()
                raise
            self.record = {
                "file": handle, "muxer": muxer, "name": path.name, "path": path, "frames": 0,
                "requested_at": time.monotonic(), "first_pts": None, "last_pts": None,
                "queued": 0, "queue": FrameQueue(), "stopping": threading.Event(),
                "done": threading.Event(), "error": None, "result": None, "warning": None,
            }
            self.record_warning = None
            self._thread(self._logs, "record MP4", muxer.stderr)
            self._thread(self._save_recording, self.record)
            return {"name": path.name, "state": "waiting-keyframe"}

    def _request_record_stop(self, warning=None):
        record, self.record = self.record, None
        if not record:
            raise ValueError("No recording is active")
        self.saving_record = record
        record["warning"] = warning
        record["stopping"].set()
        if warning:
            self.record_warning = warning
            LOG.warning("%s", warning)
        return record

    def _save_recording(self, record):
        try:
            while not record["stopping"].is_set() or not record["queue"].empty():
                try:
                    pts, packet = record["queue"].get(timeout=0.1)
                except queue.Empty:
                    continue
                pending = memoryview(packet)
                while pending:
                    written = record["muxer"].stdin.write(pending)
                    if not written:
                        raise OSError("Short recording pipe write")
                    pending = pending[written:]
                with self.condition:
                    if record["first_pts"] is None:
                        record["first_pts"] = pts
                    record["last_pts"] = pts
                    record["frames"] += 1
            record["result"] = self._finish_record(record)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            record["error"] = error
            with self.condition:
                self.record_warning = "Recording save failed; partial file retained: " + str(error)
                LOG.error("%s", self.record_warning)
        finally:
            try:
                self._close_record_muxer(record)
            finally:
                try:
                    record["file"].close()
                finally:
                    with self.condition:
                        if self.record is record:
                            self.record = None
                        if self.saving_record is record:
                            self.saving_record = None
                        record["done"].set()

    def _close_record_muxer(self, record):
        muxer = record["muxer"]
        if muxer.poll() is None:
            muxer.terminate()
            try:
                muxer.wait(timeout=3)
            except subprocess.TimeoutExpired:
                LOG.error("MP4 remuxer did not stop; terminating its PID")
                muxer.kill()
                muxer.wait()
        muxer.stdin.close()

    def _finish_record(self, record):
        part = record["path"].with_suffix(".mp4.part")
        record["muxer"].stdin.close()
        code = record["muxer"].wait(timeout=10)
        if code and record["frames"]:
            raise RuntimeError(f"MP4 remux failed (exit {code}); see service log")
        record["file"].flush()
        os.fsync(record["file"].fileno())
        record["file"].close()
        if not record["frames"]:
            part.unlink()
            saved = None
        else:
            with self.media_lock:
                os.link(part, record["path"])
                part.unlink()
            span = record["last_pts"] - record["first_pts"]
            saved = {
                "name": record["name"], "frames": record["frames"],
                "fps": (record["frames"] - 1) * 1e6 / span if span else 0,
            }
            with self.condition:
                self.last_saved = saved
        with self.condition:
            self.record_warning = record["warning"]
        return {"saved": saved, "warning": record["warning"]}

    def stop_record(self):
        with self.condition:
            record = self._request_record_stop() if self.record else self.saving_record
            if not record:
                raise ValueError("No recording is active")
        if not record["done"].wait(timeout=15):
            raise RuntimeError("Recording is still being saved; check storage performance")
        if record["error"]:
            raise record["error"]
        return record["result"]

    def photo(self):
        if not self.photo_lock.acquire(blocking=False):
            raise ValueError("A photo is already being processed")
        try:
            started = time.monotonic()
            with self.condition:
                self._healthy()
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(3)
                client.connect("/run/gc2093-photo.sock")
                with client.makefile("rb", buffering=0) as stream:
                    magic, size, pts = struct.unpack("<4sIQ", read_exact(stream, 16))
                    if magic not in (b"GCJP", b"GCER") or not 0 < size <= MAX_FRAME:
                        raise ValueError("Invalid hardware photo response")
                    if magic == b"GCER":
                        if size > 1024:
                            raise ValueError("Oversized hardware photo error")
                        raise RuntimeError("ISP photo failed: " + read_exact(stream, size).decode(errors="replace"))
                    if not pts:
                        raise ValueError("Invalid hardware photo timestamp")
                    image = read_exact(stream, size)
            captured = time.monotonic()
            if self.closing.is_set():
                raise RuntimeError("Web service is stopping")
            if not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9"):
                raise RuntimeError("Hardware returned an incomplete JPEG")
            if shutil.disk_usage(self.output).free < RESERVE + len(image):
                raise ValueError("Insufficient storage for photo")
            path = self._new_path("jpg")
            part = path.with_suffix(".jpg.part")
            created = False
            try:
                with part.open("xb") as handle:
                    created = True
                    if handle.write(image) != len(image):
                        raise OSError("Short photo write")
                    handle.flush()
                    os.fsync(handle.fileno())
                with self.media_lock:
                    os.link(part, path)
                    part.unlink()
            except OSError:
                if created:
                    part.unlink()
                raise
            finished = time.monotonic()
            LOG.info("Hardware photo captured/encoded %.3fs, saved %.3fs",
                     captured - started, finished - captured)
            return {"name": path.name, "seconds": finished - started, "pts_us": pts,
                    "capture_seconds": captured - started, "save_seconds": finished - captured}
        finally:
            self.photo_lock.release()

    def files(self):
        with self.media_lock:
            entries = []
            for path in self.output.iterdir():
                if MEDIA_NAME.fullmatch(path.name):
                    info = path.lstat()
                    if stat.S_ISREG(info.st_mode):
                        entries.append((info.st_mtime, {"name": path.name, "bytes": info.st_size}))
            return [entry for _, entry in sorted(
                entries, key=lambda item: (item[0], item[1]["name"]), reverse=True)]

    def storage(self):
        usage = shutil.disk_usage(self.output)
        return {"path": str(self.output), "free_bytes": usage.free,
                "total_bytes": usage.total, "reserve_bytes": RESERVE}

    def delete_files(self, body):
        if set(body) != {"names"} or not isinstance(body["names"], list):
            raise ValueError("Expected a list of media names")
        names = body["names"]
        if (not 1 <= len(names) <= 100 or
                any(not isinstance(name, str) or not MEDIA_NAME.fullmatch(name) for name in names) or
                len(set(names)) != len(names)):
            raise ValueError("Invalid or duplicate media names")
        with self.media_lock:
            with self.condition:
                protected = {record["name"] for record in (self.record, self.saving_record) if record}
            if any(name in protected for name in names):
                raise ValueError("Cannot delete an active or still-saving recording")
            for name in names:
                path = self.output / name
                if not stat.S_ISREG(path.lstat().st_mode):
                    raise ValueError(f"Not a regular media file: {name}")
            deleted = []
            for name in names:
                try:
                    (self.output / name).unlink()
                except OSError as error:
                    raise MediaDeletionError(name, deleted, error) from error
                deleted.append(name)
                with self.condition:
                    if self.last_saved and self.last_saved["name"] == name:
                        self.last_saved = None
                LOG.info("Deleted media %s", name)
        return {"deleted": deleted, "storage": self.storage()}

    def stop(self):
        self.closing.set()
        with self.condition:
            if self.record:
                self._request_record_stop("Web service stopped")
            saving = self.saving_record
            self.condition.notify_all()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                LOG.error("Camera did not stop gracefully; terminating its PID")
                self.process.kill()
                self.process.wait()
        for thread in self.threads:
            if thread.name != threading.current_thread().name:
                thread.join(timeout=2)
        if self.muxer and self.muxer.poll() is None:
            self.muxer.terminate()
            try:
                self.muxer.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.muxer.kill()
                self.muxer.wait()
        if saving and not saving["done"].wait(timeout=15):
            LOG.error("Recording shutdown timed out; partial file retained")
            self._close_record_muxer(saving)
            if not saving["done"].wait(timeout=3):
                LOG.error("Recording writer did not exit after remuxer shutdown")


class CameraHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, camera, token, allowed_hosts=()):
        self.camera, self.token = camera, token
        self.preview_slots = threading.BoundedSemaphore(2)
        super().__init__(address, Handler)
        self.allowed_host = f"{address[0]}:{self.server_port}"
        self.allowed_hosts = {self.allowed_host, *allowed_hosts}
        self.wildcard = address[0] == "0.0.0.0"
        if self.wildcard:
            self.allowed_hosts.discard(self.allowed_host)


class Handler(BaseHTTPRequestHandler):
    def end_headers(self):
        self.response_started = True
        super().end_headers()

    def log_message(self, message, *args):
        LOG.info("HTTP %s %s", self.client_address[0], urlsplit(self.path).path)

    def setup(self):
        super().setup()
        self.connection.settimeout(5)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def _send(self, status, content_type, data, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, value):
        self._send(status, "application/json", json.dumps(value).encode())

    def _trusted_host(self):
        host = self.headers.get("Host")
        return host in self.server.allowed_hosts or (
            self.server.wildcard and
            host == f"{self.connection.getsockname()[0]}:{self.server.server_port}")

    def _authorized(self):
        if not self._trusted_host():
            self._json(403, {"error": "Unexpected Host"})
            return False
        if self.server.token is None:
            return True
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except cookies.CookieError:
            self._json(401, {"error": "Invalid session"})
            return False
        value = jar.get("camera_session")
        if not value or not value.value.isascii() or not hmac.compare_digest(value.value, self.server.token):
            self._json(401, {"error": "Open the access URL printed by the Web service"})
            return False
        return True

    def do_GET(self):
        self.response_started = False
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/" and "token" in query and self.server.token is not None:
            supplied = query["token"][0]
            if not self._trusted_host() or not supplied.isascii() or not hmac.compare_digest(
                supplied, self.server.token
            ):
                self._json(403, {"error": "Invalid access URL"})
                return
            self._send(303, "text/plain", b"", (
                ("Location", "/"),
                ("Set-Cookie", f"camera_session={self.server.token}; HttpOnly; SameSite=Strict; Path=/"),
            ))
            return
        if not self._authorized():
            return
        try:
            if parsed.path == "/":
                self._send(200, "text/html; charset=utf-8",
                           Path(__file__).with_name("gc2093-web.html").read_bytes())
            elif parsed.path == "/api/status":
                self._json(200, self.server.camera.status())
            elif parsed.path == "/api/preview-clock":
                self._json(200, self.server.camera.clock())
            elif parsed.path == "/api/files":
                self._json(200, {"files": self.server.camera.files(), "storage": self.server.camera.storage()})
            elif parsed.path == "/preview.mp4":
                self._preview()
            elif parsed.path.startswith("/media/"):
                self._download(parsed.path[len("/media/"):], inline=query.get("view") == ["1"])
            else:
                self._json(404, {"error": "Not found"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            LOG.info("HTTP client disconnected")
        except (OSError, ValueError, RuntimeError) as error:
            LOG.warning("GET failed: %s", error)
            if self.response_started:
                self.close_connection = True
            else:
                self._json(503, {"error": str(error)})

    def do_POST(self):
        if not self._authorized():
            return
        expected_origin = "http://" + self.headers["Host"]
        if (self.headers.get("Origin", expected_origin) != expected_origin or
                self.headers.get("X-Camera-Control") != "1"):
            self._json(403, {"error": "Same-origin control header required"})
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if (not 0 <= length <= 8192 or self.headers.get("Transfer-Encoding") or
                    self.headers.get_content_type() != "application/json"):
                raise ValueError("Expected bounded JSON request")
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Incomplete request")
            body = json.loads(data)
            if not isinstance(body, dict):
                raise ValueError("Expected JSON object")
            route = urlsplit(self.path).path
            camera = self.server.camera
            if route == "/api/isp":
                with camera.condition:
                    camera._healthy()
                self._json(200, {"message": camera.control(isp_command(body, camera.model))})
            elif route == "/api/files/delete":
                self._json(200, camera.delete_files(body))
            elif body:
                raise ValueError("This action takes an empty JSON object")
            elif route == "/api/record/start":
                self._json(200, camera.start_record())
            elif route == "/api/record/stop":
                self._json(200, camera.stop_record())
            elif route == "/api/photo":
                self._json(200, camera.photo())
            else:
                self._json(404, {"error": "Not found"})
        except (BrokenPipeError, ConnectionResetError):
            LOG.info("HTTP control client disconnected")
        except (ValueError, UnicodeError) as error:
            self._json(400, {"error": str(error)})
        except MediaDeletionError as error:
            LOG.warning("Control failed: %s", error)
            self._json(503, {"error": str(error), "deleted": error.deleted})
        except FileNotFoundError as error:
            self._json(404, {"error": str(error)})
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            LOG.warning("Control failed: %s", error)
            self._json(503, {"error": str(error)})

    def _download(self, name, inline=False):
        if not MEDIA_NAME.fullmatch(name):
            self._json(404, {"error": "Unknown media name"})
            return
        path = self.server.camera.output / name
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ELOOP):
                self._json(404, {"error": "Media not found"})
                return
            raise
        handle = os.fdopen(fd, "rb")
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            handle.close()
            self._json(404, {"error": "Media not found"})
            return
        with handle:
            self.send_response(200)
            content_type = "image/jpeg" if name.endswith(".jpg") else (
                "video/mp4" if name.endswith(".mp4") else "video/h264")
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(os.fstat(handle.fileno()).st_size))
            disposition = "inline" if inline and name.endswith(".jpg") else "attachment"
            self.send_header("Content-Disposition", f'{disposition}; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            shutil.copyfileobj(handle, self.wfile, length=64 * 1024)

    def _preview(self):
        if not self.server.preview_slots.acquire(blocking=False):
            self._json(503, {"error": "At most two preview clients are supported"})
            return
        camera = self.server.camera
        try:
            with camera.condition:
                camera._healthy()
                if not camera.fragments:
                    raise RuntimeError("Preview not ready")
                if camera.bootstrap_sequence is None:
                    raise RuntimeError("Waiting for preview IDR")
                sequence = camera.bootstrap_sequence - 1
                initialization = camera.initialization
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(initialization)
            while not camera.closing.is_set():
                with camera.condition:
                    camera.condition.wait_for(
                        lambda: camera.sequence > sequence or camera.last_error or camera.closing.is_set(),
                        timeout=3,
                    )
                    camera._healthy()
                    pending = []
                    for number, data in reversed(camera.fragments):
                        if number <= sequence:
                            break
                        pending.append((number, data))
                    pending.reverse()
                    if pending and pending[0][0] != sequence + 1:
                        LOG.warning("Disconnecting slow preview client")
                        return
                for sequence, fragment in pending:
                    self.wfile.write(fragment)
        finally:
            self.server.preview_slots.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="192.168.2.9")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--allow-host", action="append", default=[], metavar="IP:PORT",
                        help="Additional trusted IPv4 Host header for a TCP forwarder")
    parser.add_argument("--no-auth", action="store_true",
                        help="Skip login on a trusted private network; anyone with access can control the camera")
    parser.add_argument("--program", type=Path, default=Path(__file__).with_name("gc2093-photo"))
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("gc2093-photo.ini"))
    parser.add_argument("--output", type=Path, default=Path("/mnt/data/gc2093-web"))
    args = parser.parse_args()
    address = ipaddress.ip_address(args.bind)
    if os.geteuid() != 0 or address.version != 4 or not 1 <= args.port <= 65535:
        parser.error("Run as root, bind a local IPv4 address (or 0.0.0.0), and choose port 1..65535")
    for host in args.allow_host:
        try:
            host_ip, host_port = host.split(":")
            ipaddress.IPv4Address(host_ip)
            if not host_port.isdecimal() or not 1 <= int(host_port) <= 65535:
                raise ValueError("Invalid port")
        except ValueError:
            parser.error("--allow-host must be an explicit IPv4 address and port")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop.set())
    try:
        model = camera_model(args.config)
    except (OSError, ValueError, configparser.Error) as error:
        parser.error(str(error))
    camera = Camera(args.program, args.config, args.output, model=model)
    camera.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = None if args.no_auth else secrets.token_urlsafe(24)
    server = CameraHTTPServer((args.bind, args.port), camera, token, args.allow_host)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        access_query = "" if token is None else f"?token={token}"
        if args.bind == "0.0.0.0":
            print(f"Camera Web ready: all local IPv4 addresses, port {args.port}; "
                  f"open http://BOARD_IP:{args.port}/{access_query}", flush=True)
        else:
            print(f"Camera Web ready: http://{args.bind}:{args.port}/{access_query}", flush=True)
        if token is None:
            LOG.warning("Login disabled: anyone with network access can view and control the camera")
        print(f"PID: {os.getpid()}. Trusted local link only; no TLS. "
              "Ctrl-C stops the service and finalizes recording.", flush=True)
        try:
            camera.start()
        except (OSError, RuntimeError) as error:
            LOG.error("Camera unavailable; HTTP and saved files remain accessible: %s", error)
        stop.wait()
    finally:
        server.shutdown()
        serving.join()
        server.server_close()
        camera.stop()


if __name__ == "__main__":
    main()

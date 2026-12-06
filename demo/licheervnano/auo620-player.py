#!/usr/bin/env python3
"""Loop a native-resolution H264 MP4 using the AUO620 hardware decoder/player."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import signal
import struct
import subprocess
import sys


MAX_VIDEO_BYTES = 32 * 1024 * 1024
MAX_PACKET_BYTES = 4 * 1024 * 1024


def video_fps(info):
    videos = [stream for stream in info["streams"] if stream["codec_type"] == "video"]
    if not videos:
        raise ValueError("No video stream")
    stream = videos[0]
    if (stream["codec_name"], stream["width"], stream["height"]) != ("h264", 720, 1280):
        raise ValueError("This player requires 720x1280 H264 video; no implicit conversion")
    fps = Fraction(stream["avg_frame_rate"])
    if fps != Fraction(stream["r_frame_rate"]) or not 1 <= fps <= 60:
        raise ValueError("This player requires a constant frame rate between 1 and 60 FPS")
    return fps


def access_units(data):
    starts = [match.start() for match in re.finditer(rb"\x00\x00(?:\x00)?\x01(.)", data, re.S)
              if match.group(1)[0] & 31 == 9]
    if not starts:
        raise ValueError("Demuxed H264 has no access-unit delimiters")
    starts[0] = 0
    packets = []
    for start, end in zip(starts, starts[1:] + [len(data)]):
        length = end - start
        if not 0 < length <= MAX_PACKET_BYTES:
            raise ValueError("Invalid or oversized H264 access unit")
        packets.append(struct.pack("<I", length) + data[start:end])
    return packets


class Player:
    def __init__(self):
        self.children = []
        self.stopping = False

    def stop(self, signal_number=None, frame=None):
        self.stopping = True
        for child in self.children:
            if child.poll() is None:
                try:
                    child.terminate()
                except ProcessLookupError:
                    pass

    def spawn(self, command, **kwargs):
        if self.stopping:
            raise InterruptedError("Playback stopped")
        child = subprocess.Popen(command, **kwargs)
        self.children.append(child)
        if self.stopping:
            self.stop()
        return child

    def finish(self):
        self.stop()
        for child in self.children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                print(f"Player child PID {child.pid} did not stop; terminating it", file=sys.stderr)
                child.kill()
                child.wait()
                raise RuntimeError("Player child did not stop gracefully")

    def play(self, source, renderer):
        if not source.is_file():
            raise FileNotFoundError(source)
        probe = self.spawn(
            ["/usr/bin/ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate",
             "-of", "json", str(source)], stdout=subprocess.PIPE)
        metadata, _ = probe.communicate(timeout=15)
        if self.stopping:
            return
        if probe.returncode:
            raise RuntimeError(f"Video probing failed: exit {probe.returncode}")
        fps = video_fps(json.loads(metadata))
        demux = self.spawn(
            ["/usr/bin/ffmpeg", "-v", "error", "-nostdin", "-i", str(source),
             "-map", "0:v:0", "-an", "-c:v", "copy", "-bsf:v",
             "h264_mp4toannexb,h264_metadata=aud=insert", "-f", "h264", "pipe:1"],
            stdout=subprocess.PIPE)
        data = demux.stdout.read(MAX_VIDEO_BYTES + 1)
        if len(data) > MAX_VIDEO_BYTES:
            raise ValueError("Compressed video exceeds the 32 MiB in-memory loop limit")
        code = demux.wait(timeout=15)
        if self.stopping:
            return
        if code:
            raise RuntimeError(f"Video demux failed: exit {code}")
        packets = access_units(data)
        print(f"Looping {source}: {len(packets)} frames, {float(fps):.3f} FPS; audio disabled",
              flush=True)
        video = self.spawn([str(renderer), str(float(fps))], stdin=subprocess.PIPE, bufsize=0)
        try:
            while not self.stopping:
                for packet in packets:
                    if self.stopping:
                        break
                    pending = memoryview(packet)
                    while pending and not self.stopping:
                        written = video.stdin.write(pending)
                        if not written:
                            raise RuntimeError("Short write to hardware video player")
                        pending = pending[written:]
        except BrokenPipeError:
            code = video.wait(timeout=10)
            if not self.stopping:
                raise RuntimeError(f"Hardware video player exited: {code}")
        finally:
            if video.poll() is None:
                self.stop()
            video.stdin.close()
        code = video.wait(timeout=10)
        if code:
            raise RuntimeError(f"Hardware video player failed: exit {code}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path, default=Path("/root/bizhi.mp4"))
    parser.add_argument("--renderer", type=Path,
                        default=Path(__file__).resolve().with_name("auo620-video"))
    args = parser.parse_args()
    player = Player()
    signal.signal(signal.SIGTERM, player.stop)
    signal.signal(signal.SIGINT, player.stop)
    result = 0
    try:
        player.play(args.video.resolve(), args.renderer.resolve())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, RuntimeError) as error:
        if not (player.stopping and isinstance(error, InterruptedError)):
            print(f"AUO620 video error: {error}", file=sys.stderr, flush=True)
            result = 1
    finally:
        try:
            player.finish()
        except RuntimeError as error:
            print(f"AUO620 video cleanup error: {error}", file=sys.stderr, flush=True)
            result = 1
    return result


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
import importlib.util
import io
from pathlib import Path
import signal
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock


DIRECTORY = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("auo620_player", DIRECTORY / "auo620-player.py")
player = importlib.util.module_from_spec(spec)
spec.loader.exec_module(player)


class VideoTests(unittest.TestCase):
    def test_access_units_keep_headers_and_handle_both_start_codes(self):
        headers = b"\x00\x00\x00\x01\x67sps"
        first = b"\x00\x00\x01\x09aud\x00\x00\x01\x65first"
        second = b"\x00\x00\x00\x01\x09aud\x00\x00\x01\x41second"
        packets = player.access_units(headers + first + second)
        self.assertEqual([packet[4:] for packet in packets], [headers + first, second])
        for packet in packets:
            self.assertEqual(struct.unpack("<I", packet[:4])[0], len(packet) - 4)
        with self.assertRaises(ValueError):
            player.access_units(b"\x00\x00\x01\x65missing-aud")
        with self.assertRaises(ValueError):
            player.access_units(first + b"x" * player.MAX_PACKET_BYTES)

    def test_video_constraints_reject_unsupported_inputs(self):
        stream = dict(codec_type="video", codec_name="h264", width=720, height=1280,
                      avg_frame_rate="24/1", r_frame_rate="24/1")
        self.assertEqual(player.video_fps({"streams": [stream]}), 24)
        for change in (dict(codec_name="hevc"), dict(width=1280, height=720),
                       dict(r_frame_rate="30/1"), dict(avg_frame_rate="0/0")):
            with self.assertRaises((ValueError, ZeroDivisionError)):
                player.video_fps({"streams": [dict(stream, **change)]})

    def test_renderer_exit_is_not_reported_as_success(self):
        metadata = b'{"streams":[{"codec_type":"video","codec_name":"h264","width":720,' \
                   b'"height":1280,"avg_frame_rate":"24/1","r_frame_rate":"24/1"}]}'
        probe = Mock(returncode=0)
        probe.communicate.return_value = (metadata, None)
        demux = Mock(stdout=io.BytesIO(b"\x00\x00\x01\x09aud\x00\x00\x01\x65frame"))
        demux.wait.return_value = 0
        renderer = Mock()
        renderer.stdin.write.side_effect = BrokenPipeError()
        renderer.wait.return_value = 23
        renderer.poll.return_value = 23
        instance = player.Player()
        instance.spawn = Mock(side_effect=[probe, demux, renderer])
        with tempfile.NamedTemporaryFile() as source:
            with self.assertRaisesRegex(RuntimeError, "exited: 23"):
                instance.play(Path(source.name), Path("/test/renderer"))

    def test_packet_sender_retries_full_buffer_and_stops_without_error(self):
        source = (DIRECTORY / "auo620-video.c").read_text()
        functions = "static int read_exact" + source.split("static int read_exact", 1)[1].split(
            "\nint main(", 1)[0]
        harness = r"""
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#define CVI_TRUE 1
#define CVI_ERR_VDEC_BUF_FULL 15
typedef struct {
    uint32_t u32Len;
    uint8_t *pu8Addr;
    int bEndOfFrame, bDisplay;
} VDEC_STREAM_S;
static volatile sig_atomic_t stopping;
static atomic_bool failed;
static int attempts;
static int CVI_VDEC_SendStream(int channel, VDEC_STREAM_S *stream, int timeout) {
    (void)channel; (void)timeout;
    assert(stream->u32Len == 3 && stream->pu8Addr[0] == 'a');
    if (++attempts < 3) return CVI_ERR_VDEC_BUF_FULL;
    stopping = 1;
    return 0;
}
#define SDK(call) (call)
"""
        harness += functions + r"""
int main(void) {
    send_packets(NULL);
    assert(attempts == 3 && !atomic_load(&failed));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "test.c"
            executable = Path(temporary) / "test"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(source),
                            "-o", str(executable)], check=True, capture_output=True)
            subprocess.run([str(executable)], input=struct.pack("<I", 3) + b"abc",
                           check=True, capture_output=True, timeout=5)

    def test_vpss_mode_preserves_active_groups_and_verifies_idle_transition(self):
        source = (DIRECTORY / "auo620-video.c").read_text()
        function = "static int video_vpss_mode" + source.split(
            "static int video_vpss_mode", 1)[1].split("\nstatic int video_output_start", 1)[0]
        harness = r"""
#include <assert.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#define CVI_SUCCESS 0
#define CVI_ERR_VPSS_UNEXIST 2
#define VPSS_MAX_GRP_NUM 16
#define VPSS_MODE_SINGLE 0
#define VPSS_MODE_DUAL 1
#define VPSS_INPUT_ISP 0
#define VPSS_INPUT_MEM 1
typedef struct { int enMode, aenInput[2]; } VPSS_MODE_S;
typedef struct { int unused; } VPSS_GRP_ATTR_S;
static VPSS_MODE_S mode;
static atomic_bool failed;
static int occupied = -1, group_error, sets, queries;
static bool ignore_set;
static int CVI_SYS_GetVPSSModeEx(VPSS_MODE_S *out) { *out = mode; return 0; }
static int CVI_SYS_SetVPSSModeEx(VPSS_MODE_S *in) {
    sets++;
    if (!ignore_set) mode = *in;
    return 0;
}
static int CVI_VPSS_GetGrpAttr(int group, VPSS_GRP_ATTR_S *attr) {
    (void)attr; queries++;
    if (group_error) return group_error;
    return group == occupied ? CVI_SUCCESS : CVI_ERR_VPSS_UNEXIST;
}
static int sdk(int result) {
    if (!result) return 0;
    atomic_store(&failed, true);
    return -1;
}
#define SDK(call) sdk(call)
"""
        harness += function + r"""
int main(void) {
    mode = (VPSS_MODE_S){VPSS_MODE_DUAL, {VPSS_INPUT_ISP, VPSS_INPUT_MEM}};
    occupied = 0;
    assert(video_vpss_mode() == 0 && !sets && !queries);
    mode.enMode = VPSS_MODE_SINGLE;
    occupied = 3;
    assert(video_vpss_mode() == -1 && !sets && atomic_load(&failed));
    occupied = -1;
    atomic_store(&failed, false);
    assert(video_vpss_mode() == 0 && sets == 1 && !atomic_load(&failed));
    assert(mode.enMode == VPSS_MODE_DUAL && mode.aenInput[1] == VPSS_INPUT_MEM);
    mode.enMode = VPSS_MODE_SINGLE;
    ignore_set = true;
    assert(video_vpss_mode() == -1 && sets == 2 && atomic_load(&failed));
    atomic_store(&failed, false);
    group_error = 99;
    assert(video_vpss_mode() == -1 && sets == 2 && atomic_load(&failed));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "mode.c"
            executable = Path(temporary) / "mode"
            source.write_text(harness)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(source),
                            "-o", str(executable)], check=True, capture_output=True)
            subprocess.run([str(executable)], check=True, capture_output=True, timeout=5)

    def test_service_stop_verifies_identity_and_stops_owned_process(self):
        sdk = DIRECTORY.parents[1]
        service = (sdk / "buildroot/board/cvitek/SG200X/overlay/etc/init.d/S98auo620-video").read_text()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pidfile = root / "player.pid"
            fake = root / "player.py"
            fake.write_text("import time\ntime.sleep(60)\n")
            service = service.replace("/run/auo620-video.pid", str(pidfile)).replace(
                "/opt/auo620-player/auo620-player.py", str(fake)).replace(
                "/etc/auo620-video.conf", str(root / "absent.conf"))
            script = root / "service"
            script.write_text(service)
            unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            try:
                pidfile.write_text(str(unrelated.pid))
                subprocess.run(["sh", str(script), "stop"], check=True, capture_output=True)
                self.assertIsNone(unrelated.poll())
            finally:
                unrelated.terminate()
                unrelated.wait(timeout=5)
            owned = subprocess.Popen([sys.executable, str(fake)])
            try:
                pidfile.write_text(str(owned.pid))
                result = subprocess.run(["sh", str(script), "stop"], capture_output=True,
                                        text=True, check=True, timeout=5)
                self.assertIn("video stopped", result.stdout)
                self.assertEqual(owned.wait(timeout=5), -signal.SIGTERM)
                self.assertFalse(pidfile.exists())
            finally:
                if owned.poll() is None:
                    owned.terminate()
                    owned.wait(timeout=5)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("debugfs"),
                         "ext4 tools are required for video payload injection")
    def test_image_injection_contains_player_and_autostart_but_not_private_video(self):
        sdk = DIRECTORY.parents[1]
        source = (DIRECTORY / "package-auo620-test.sh").read_text()
        marker = 'if [[ "$AUO620_VIDEO" == 1 ]]; then\n    player='
        block = marker + source.split(marker, 1)[1].split(
            '\nif [[ "$camera" == 1 ]]; then', 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tree = root / "tree"
            (tree / "opt").mkdir(parents=True)
            (tree / "etc/init.d").mkdir(parents=True)
            rootfs = root / "root.ext4"
            with rootfs.open("wb") as image:
                image.truncate(8 * 1024 * 1024)
            subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(tree), str(rootfs)],
                           check=True, capture_output=True)
            prefix = (f'sdk="{sdk}"\nwork="{root}"\nrootfs="{rootfs}"\n'
                      f'package_dir="{root}/package"\n')
            subprocess.run(["bash", "-c", "set -euo pipefail\n" + prefix +
                            "AUO620_VIDEO=1\n" + block], check=True, capture_output=True)
            expected = {
                "/opt/auo620-player/auo620-video":
                    sdk / "install/soc_sg2002_licheervnano_sd/development/auo620-player/auo620-video",
                "/opt/auo620-player/auo620-player.py": DIRECTORY / "auo620-player.py",
                "/opt/auo620-player/auo620-video-start": DIRECTORY / "auo620-video-start",
                "/etc/init.d/S98auo620-video":
                    sdk / "buildroot/board/cvitek/SG200X/overlay/etc/init.d/S98auo620-video",
                "/etc/auo620-video.conf":
                    sdk / "buildroot/board/cvitek/SG200X/overlay/etc/auo620-video.conf",
            }
            for remote, local in expected.items():
                extracted = root / "readback"
                subprocess.run(["debugfs", "-R", f"dump {remote} {extracted}", str(rootfs)],
                               check=True, capture_output=True)
                self.assertEqual(extracted.read_bytes(), local.read_bytes())
                extracted.unlink()
                if not remote.endswith(".conf"):
                    info = subprocess.check_output(
                        ["debugfs", "-R", f"stat {remote}", str(rootfs)], text=True)
                    self.assertIn("Mode:  0755", info)
            info = subprocess.check_output(
                ["debugfs", "-R", "stat /root/bizhi.mp4", str(rootfs)], text=True)
            self.assertNotIn("Inode:", info)


if __name__ == "__main__":
    unittest.main()

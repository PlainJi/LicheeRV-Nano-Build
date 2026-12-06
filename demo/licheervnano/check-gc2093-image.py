#!/usr/bin/env python3
"""Audit a packaged camera/screen image without mounting it or executing target binaries."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import struct
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--base", type=Path, help="Check unchanged partition geometry")
    parser.add_argument("--authorized-keys", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--extract-web", type=Path)
    parser.add_argument("--require-lvgl", action="store_true",
                        help="Require the official LVGL benchmark and license in a combined image")
    parser.add_argument("--require-video", action="store_true",
                        help="Require the AUO620 hardware video player and boot service")
    args = parser.parse_args()
    sdk = Path(__file__).resolve().parents[2]
    host = sdk / "buildroot/output/host"
    env = dict(os.environ, LD_LIBRARY_PATH=str(host / "lib"))
    debugfs = str(host / "sbin/debugfs")
    image = args.image.resolve()
    results = {}
    with image.open("rb") as handle:
        header = handle.read(512)
    assert header[510:512] == b"\x55\xaa", "Invalid MBR"
    assert header[450] in (0xb, 0xc, 0xe) and header[466] == 0x83, "Unexpected partitions"
    boot_start, boot_sectors = struct.unpack_from("<II", header, 454)
    root_start, root_sectors = struct.unpack_from("<II", header, 470)
    assert boot_start > 0 and boot_sectors > 0 and root_sectors > 0
    assert boot_start + boot_sectors <= root_start
    assert image.stat().st_size == (root_start + root_sectors) * 512, "Invalid image size"

    with tempfile.TemporaryDirectory(prefix="gc2093-image-audit-") as temporary:
        work = Path(temporary)
        rootfs = work / "rootfs.ext4"
        subprocess.run([
            "dd", "if=" + str(image), "of=" + str(rootfs), "bs=4M",
            "iflag=skip_bytes,count_bytes", "skip=" + str(root_start * 512),
            "count=" + str(root_sectors * 512), "status=none",
        ], check=True)

        def metadata(path):
            result = subprocess.run(
                [debugfs, "-R", "stat " + path, str(rootfs)],
                env=env, text=True, capture_output=True, check=True,
            )
            return result.stdout

        def resolve(path):
            pending = posixpath.normpath(path).split("/")[1:]
            resolved, followed = "/", 0
            while pending:
                current = posixpath.join(resolved, pending.pop(0))
                info = metadata(current)
                if "Inode:" not in info:
                    raise FileNotFoundError(current)
                if "Type: symlink" in info:
                    target = re.search(r'Fast link dest: "(.*?)"', info)
                    if not target:
                        raise RuntimeError("Unsupported long symlink: " + current)
                    destination = target.group(1)
                    if not destination.startswith("/"):
                        destination = posixpath.join(resolved, destination)
                    pending = posixpath.normpath(destination).split("/")[1:] + pending
                    resolved, followed = "/", followed + 1
                    if followed > 40:
                        raise RuntimeError("Symlink loop: " + path)
                else:
                    resolved = current
            return resolved

        def dump(path):
            path = resolve(path)
            local = work / ("file-" + hashlib.sha256(path.encode()).hexdigest())
            if not local.exists():
                subprocess.run(
                    [debugfs, "-R", "dump " + path + " " + str(local), str(rootfs)],
                    env=env, check=True, capture_output=True,
                )
                assert local.is_file(), "Could not extract " + path
            return local

        overlay = "buildroot/board/cvitek/SG200X/overlay"
        matches = {
            "/opt/gc2093-test/gc2093-photo": "middleware/v2/sample/sensor_test/sensor_test",
            "/opt/gc2093-test/soph_mipi_rx.ko": "osdrv/interdrv/v2/cif/soph_mipi_rx.ko",
            "/opt/gc2093-test/README.md": "licheervnano-dev-log/gc2093-validation.md",
            "/etc/gc2093-photo.ini": "demo/licheervnano/gc2093-photo.ini",
            "/mnt/system/ko/loadsystemko.sh": overlay + "/mnt/system/ko/loadsystemko.sh",
            "/mnt/system/ko/soph_mipi_rx.ko": "osdrv/interdrv/v2/cif/soph_mipi_rx.ko",
            "/mnt/system/ko/soph_mipi_tx.ko": "osdrv/interdrv/v2/vo/soph_mipi_tx.ko",
            "/mnt/system/ko/soph_vo.ko": "osdrv/interdrv/v2/vo/soph_vo.ko",
            "/mnt/system/ko/soph_vpss.ko": "osdrv/interdrv/v2/vpss/soph_vpss.ko",
            "/opt/auo620-test/sample_dsi": "middleware/v2/sample/mipi_tx/sample_dsi",
            "/opt/auo620-test/soph_mipi_tx.ko": "osdrv/interdrv/v2/vo/soph_mipi_tx.ko",
            "/opt/auo620-test/soph_vpss.ko": "osdrv/interdrv/v2/vpss/soph_vpss.ko",
            "/opt/auo620-test/auo620-test.sh": "demo/licheervnano/auo620-test.sh",
            "/opt/auo620-test/README.md": "licheervnano-dev-log/auo620-validation.md",
            "/etc/init.d/S49ntp": "buildroot/output/target/etc/init.d/S49ntp",
            "/etc/ntp.conf": "buildroot/package/ntp/ntpd.etc.conf",
            "/etc/init.d/S50sshd": "buildroot/package/openssh/S50sshd",
            "/etc/ssh/sshd_config": overlay + "/etc/ssh/sshd_config",
        }
        for name in (
            "gc2093-web.py", "gc2093-web.html", "gc2093-web-start",
            "gc2093-photo.ini", "gc2093-photo.sh", "gc2093-video.sh",
            "gc2093-ctl.sh", "gc2093-raw-preview.py",
            "os04a10-photo.ini", "camera-setup", "camera-select",
        ):
            matches["/opt/gc2093-test/" + name] = "demo/licheervnano/" + name
        for name in ("S00kmod", "S02config", "S04backlight", "S08usbdev", "S30gadget_nic",
                     "S31rndis_internet", "S99gc2093-web"):
            matches["/etc/init.d/" + name] = overlay + "/etc/init.d/" + name
        lvgl_present = "Inode:" in metadata("/opt/lvgl-demo/lvgl-demo")
        assert not args.require_lvgl or lvgl_present, "Required LVGL benchmark is missing"
        if lvgl_present:
            for name in ("lvgl-demo", "LVGL-LICENCE.txt"):
                matches["/opt/lvgl-demo/" + name] = (
                    "install/soc_sg2002_licheervnano_sd/development/lvgl-demo/" + name)
            assert "Mode:  0755" in metadata("/opt/lvgl-demo/lvgl-demo")
            elf = subprocess.check_output(
                ["readelf", "-h", "-l", str(dump("/opt/lvgl-demo/lvgl-demo"))], text=True)
            assert "RISC-V" in elf and "ELF64" in elf and "INTERP" not in elf
            symbols = subprocess.check_output(
                ["readelf", "-Ws", str(dump("/opt/lvgl-demo/lvgl-demo"))], text=True)
            assert re.search(r"FUNC.*\blv_demo_benchmark$", symbols, re.M), "Not the official benchmark"
        video_present = "Inode:" in metadata("/opt/auo620-player/auo620-video")
        assert not args.require_video or video_present, "Required video player is missing"
        if video_present:
            matches.update({
                "/opt/auo620-player/auo620-video":
                    "install/soc_sg2002_licheervnano_sd/development/auo620-player/auo620-video",
                "/opt/auo620-player/auo620-player.py": "demo/licheervnano/auo620-player.py",
                "/opt/auo620-player/auo620-video-start": "demo/licheervnano/auo620-video-start",
                "/etc/init.d/S98auo620-video": overlay + "/etc/init.d/S98auo620-video",
                "/etc/auo620-video.conf": overlay + "/etc/auo620-video.conf",
            })
            for path in ("/opt/auo620-player/auo620-video", "/opt/auo620-player/auo620-player.py",
                         "/opt/auo620-player/auo620-video-start", "/etc/init.d/S98auo620-video"):
                assert "Mode:  0755" in metadata(path), path
            elf = subprocess.check_output(
                ["readelf", "-h", "-l", str(dump("/opt/auo620-player/auo620-video"))], text=True)
            assert "RISC-V" in elf and "ELF64" in elf and "INTERP" not in elf
            compile(dump("/opt/auo620-player/auo620-player.py").read_text(), "auo620-player.py", "exec")
            for path in ("/opt/auo620-player/auo620-video-start", "/etc/init.d/S98auo620-video",
                         "/etc/auo620-video.conf"):
                subprocess.run(["sh", "-n", str(dump(path))], check=True)
        for remote, source in matches.items():
            data = dump(remote).read_bytes()
            assert data == (sdk / source).read_bytes(), "Source mismatch: " + remote
            results[remote] = {"source": source, "sha256": hashlib.sha256(data).hexdigest()}
            print("MATCH", remote, flush=True)
        for path in (
            "/opt/gc2093-test/gc2093-photo", "/opt/gc2093-test/gc2093-web-start",
            "/etc/init.d/S99gc2093-web", "/etc/init.d/S50sshd",
            "/opt/auo620-test/sample_dsi",
            "/opt/gc2093-test/camera-setup", "/opt/gc2093-test/camera-select",
        ):
            assert "Mode:  0755" in metadata(path), "Not executable: " + path
        for path, mode, kind in (
            ("/root/.ssh", "0700", "directory"),
            ("/root/.ssh/authorized_keys", "0600", "regular"),
        ):
            info = metadata(path)
            assert "Type: " + kind in info and "Mode:  " + mode in info, path
            assert re.search(r"User:\s+0\s+Group:\s+0\b", info), "Not root-owned: " + path
        root_info = metadata("/root")
        assert re.search(r"User:\s+0\s+Group:\s+0\b", root_info)
        root_mode = re.search(r"Mode:\s+([0-7]+)", root_info)
        assert root_mode and not int(root_mode.group(1), 8) & 0o022, "Unsafe root home permissions"
        keys = dump("/root/.ssh/authorized_keys")
        assert keys.read_bytes() == args.authorized_keys.read_bytes(), "Wrong authorized public keys"
        subprocess.run(["ssh-keygen", "-l", "-f", str(keys)], check=True, capture_output=True)
        results["ssh_authorization"] = {"keys_match": True, "directory_mode": "0700",
                                        "file_mode": "0600", "uid": 0, "gid": 0}
        print("SSH public keys, root ownership and 0700/0600 modes verified", flush=True)

        assert dump("/etc/timezone").read_text().strip() == "Asia/Shanghai"
        assert dump("/etc/localtime").read_bytes() == dump("/usr/share/zoneinfo/Asia/Shanghai").read_bytes()
        for name in ("gc2093-web.py",):
            compile(dump("/opt/gc2093-test/" + name).read_text(), name, "exec")
        for path in ("/opt/gc2093-test/gc2093-web-start", "/etc/init.d/S99gc2093-web"):
            subprocess.run(["sh", "-n", str(dump(path))], check=True)
        for path in ("/opt/gc2093-test/gc2093-photo", "/opt/auo620-test/sample_dsi"):
            elf = subprocess.check_output(["readelf", "-h", "-l", str(dump(path))], text=True)
            assert "RISC-V" in elf and "ELF64" in elf and "INTERP" not in elf, path
        for path in ("/mnt/system/ko/soph_mipi_rx.ko", "/mnt/system/ko/soph_mipi_tx.ko",
                     "/mnt/system/ko/soph_vo.ko", "/mnt/system/ko/soph_vpss.ko"):
            assert b"vermagic=5.10.4-tag- preempt mod_unload riscv" in dump(path).read_bytes(), path

        libraries = set()
        pending = ["/usr/bin/python3", "/usr/bin/ffmpeg", "/usr/sbin/ntpd",
                   "/usr/sbin/sshd", "/usr/bin/ssh-keygen"]
        if video_present:
            pending.append("/usr/bin/ffprobe")
        while pending:
            path = resolve(pending.pop())
            if path in libraries:
                continue
            libraries.add(path)
            elf = subprocess.check_output(["readelf", "-h", "-l", "-d", str(dump(path))], text=True)
            assert "RISC-V" in elf and "ELF64" in elf, path
            interpreter = re.search(r"Requesting program interpreter: (.*?)\]", elf)
            if interpreter:
                pending.append(interpreter.group(1))
            for name in re.findall(r"Shared library: \[(.*?)\]", elf):
                for directory in ("/usr/lib", "/lib", "/mnt/system/lib"):
                    try:
                        dependency = resolve(posixpath.join(directory, name))
                        break
                    except FileNotFoundError:
                        continue
                else:
                    raise RuntimeError("Missing library " + name + " for " + path)
                pending.append(dependency)
        results["runtime_dependencies"] = sorted(libraries)
        results["runtime_sha256"] = {
            path: hashlib.sha256(dump(path).read_bytes()).hexdigest() for path in sorted(libraries)
        }
        print("RISC-V Python/FFmpeg/NTP/SSH dependency closure:", len(libraries), "files", flush=True)

        if args.base:
            with args.base.open("rb") as handle:
                assert handle.read(512) == header, "Base partition table changed"
            assert args.base.stat().st_size == image.stat().st_size, "Base geometry changed"
            results["base_image"] = {
                "name": args.base.name, "geometry_matches": True,
            }
            print("Partition geometry matches compatible base", flush=True)

        for name in (
            "usb.dev", "usb.ncm", "usb.rndis", "rndis.ipv4_address",
            "usb.rndis.host_mac", "usb.rndis.dev_mac", "fip.bin", "boot.sd",
        ):
            destination = work / ("boot-" + name)
            subprocess.run([
                "mcopy", "-i", str(image) + "@@" + str(boot_start * 512),
                "::" + name, str(destination),
            ], check=True, capture_output=True)
            source = (sdk / "install/soc_sg2002_licheervnano_sd/rawimages/boot.sd" if name == "boot.sd"
                      else sdk / "install/soc_sg2002_licheervnano_sd/fip.bin" if name == "fip.bin"
                      else sdk / "build/boards/sg200x/sg2002_licheervnano_sd" / name)
            if name == "boot.sd":
                assert destination.read_bytes()[:4] == b"\xd0\x0d\xfe\xed", "SD boot.sd is not raw FIT"
            if source.exists():
                assert destination.read_bytes() == source.read_bytes(), name
            else:
                assert destination.stat().st_size == 0, name
            results["boot/" + name] = {"sha256": hashlib.sha256(destination.read_bytes()).hexdigest()}
            print("BOOT MATCH", name, flush=True)
        subprocess.run([str(host / "sbin/e2fsck"), "-fn", str(rootfs)], env=env, check=True)
        if args.extract_web:
            args.extract_web.mkdir(parents=True, exist_ok=False)
            for name in ("gc2093-web.py", "gc2093-web.html", "gc2093-web-start"):
                (args.extract_web / name).write_bytes(dump("/opt/gc2093-test/" + name).read_bytes())

    results["image_bytes"] = image.stat().st_size
    results["source_commit"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=sdk, text=True).strip()
    digest = hashlib.sha256()
    with image.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    results["image_sha256"] = digest.hexdigest()
    if args.report:
        args.report.write_text(json.dumps(results, indent=2) + "\n")
    print("FINAL IMAGE VERIFIED", image)
    print("SHA256", digest.hexdigest())


if __name__ == "__main__":
    main()

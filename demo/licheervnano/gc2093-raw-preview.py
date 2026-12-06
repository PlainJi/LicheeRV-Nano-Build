#!/usr/bin/env python3
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def convert(raw_path, output_path):
    import cv2
    import numpy as np

    data = np.fromfile(raw_path, dtype=np.uint8)
    if data.size != 1920 * 1080 * 3 // 2:
        raise ValueError("Expected one packed RAW12 1920x1080 frame")
    packed = data.reshape(-1, 3).astype(np.uint16)
    bayer = np.empty(1920 * 1080, dtype=np.uint16)
    bayer[0::2] = (packed[:, 0] << 4) | (packed[:, 2] & 15)
    bayer[1::2] = (packed[:, 1] << 4) | (packed[:, 2] >> 4)
    bayer = bayer.reshape(1080, 1920)
    low, high = int(bayer.min()), int(bayer.max())
    rgb_linear = cv2.demosaicing(bayer, cv2.COLOR_BayerRGGB2RGB)
    del packed, data, bayer
    levels = np.clip((np.arange(4096, dtype=np.float32) - 256.0) / (4095.0 - 256.0), 0.0, 1.0)
    curve = np.rint(cv2.pow(levels.reshape(1, -1), 1.0 / 2.2).reshape(-1) * 255.0).astype(np.uint8)
    rgb = curve[rgb_linear]
    del rgb_linear
    created = False
    try:
        with output_path.open("xb") as output:
            created = True
            output.write(b"P6\n1920 1080\n255\n")
            output.write(rgb.tobytes())
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        if created:
            output_path.unlink(missing_ok=True)
        raise
    print(f"Saved software RAW preview: {output_path}; RAW range={low}..{high}")
    if high - low < 64:
        print("Low RAW contrast: check lens cover, illumination and sensor initialization. "
              "This is not a verified scene image.", file=sys.stderr)
        print("Software preview: approximate black level 256 and gamma 2.2; "
            "ISP, auto exposure, white balance and color calibration remain unverified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--input-raw", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    if args.input_raw:
        convert(args.input_raw, args.output)
    else:
        directory = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix="gc2093-raw-") as temporary:
            raw = Path(temporary) / "frame.raw"
            subprocess.run([str(directory / "gc2093-photo"), "--gc2093-raw",
                            str(directory / "gc2093-photo.ini"), str(raw)], check=True)
            convert(raw, args.output)
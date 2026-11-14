#!/usr/bin/env python3
import argparse
import re
from pathlib import Path


def check(sdk, reference):
    header = sdk / "middleware/v2/component/panel/sg200x/dsi_hx8394f_auo620.h"
    source = header.read_text()
    expected = []
    for match in re.finditer(r"SSD_Single\(([^)]*)\)", reference.read_text()):
        payload = [int(value.strip(), 16) for value in match[1].split(",")]
        if payload == [0xc3]:
            continue
        if payload[0] == 0xba:
            assert payload[1] == 0x73, "Unexpected manufacturer BA setting"
            payload[1] = 0x71
        expected.append(payload)
    arrays = {
        match[1]: [int(value, 16) for value in re.findall(r"0x[0-9a-fA-F]+", match[2])]
        for match in re.finditer(r"static CVI_U8 (\w+)\[\] = \{(.*?)\};", source, re.S)
    }
    entries = re.findall(
        r"\.delay = (\d+), \.data_type = (0x\w+), \.size = sizeof\((\w+)\), \.data = (\w+)",
        source,
    )
    assert len(expected) == len(entries) == 18, "Unexpected command count"
    actual = []
    for delay, packet_type, size_name, data_name in entries:
        assert size_name == data_name, "Command size/data mismatch"
        payload = arrays[data_name]
        actual.append(payload)
        required_type = 0x05 if len(payload) == 1 else 0x15 if len(payload) == 2 else 0x39
        assert int(packet_type, 16) == required_type, "Incorrect DCS packet type"
        assert payload[0] not in (0xbb, 0xc3), "Unexpected OTP/ID write command"
    assert actual == expected, "Initialization differs from approved candidate changes"
    assert [int(entry[0]) for entry in entries] == [0] * 15 + [5, 120, 20], "Unexpected delays"
    assert ".lane_id = {MIPI_TX_LANE_0, MIPI_TX_LANE_CLK, MIPI_TX_LANE_1, -1, -1}" in source
    assert ".lane_pn_swap = {false, false, false, false, false}" in source
    values = {}
    for name in ("hsa_pixels", "hbp_pixels", "hfp_pixels", "hline_pixels", "vsa_lines",
                 "vbp_lines", "vfp_lines", "active_lines"):
        values[name] = int(re.search(r"\.vid_" + name + r" = (\d+)", source)[1])
    assert values["hline_pixels"] == 720 and values["active_lines"] == 1280
    horizontal_total = sum(values[name] for name in ("hsa_pixels", "hbp_pixels", "hfp_pixels", "hline_pixels"))
    vertical_total = sum(values[name] for name in ("vsa_lines", "vbp_lines", "vfp_lines", "active_lines"))
    pixel_clock = int(re.search(r"\.pixel_clk = (\d+)", source)[1])
    refresh = pixel_clock * 1000 / horizontal_total / vertical_total
    assert 59.9 < refresh < 60.1, "Unexpected candidate refresh rate"
    print(f"PASS: {len(entries)} DCS commands match manufacturer data with BA=0x71 and C3 omitted")
    print(f"Candidate only: {horizontal_total}x{vertical_total} total, {refresh:.3f} Hz, "
          f"{pixel_clock * 24 / 2 / 1000:.3f} Mbps/lane before SDK timing adjustments")
    print("This check does not verify panel support, electrical safety or physical display output.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    check(Path(__file__).resolve().parents[1], args.reference)
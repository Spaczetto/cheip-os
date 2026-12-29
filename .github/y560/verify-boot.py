"""Reject a generic or incorrectly packaged lk2nd Android boot image."""
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def verify_board(blob):
    with TemporaryDirectory() as work:
        tree = Path(work) / "candidate.dtb"
        tree.write_bytes(blob)
        node = "/lk2nd/huawei-y560"

        def prop(path, key, kind="s"):
            return subprocess.check_output(
                ["fdtget", "-t", kind, tree, path, key], text=True
            ).strip()

        if subprocess.check_output(["fdtget", "-l", tree, "/lk2nd"], text=True).split() != ["huawei-y560"]:
            raise ValueError("Expected the dedicated Y560-L01 profile")
        panel = node + "/panel/qcom,dsi_panel_hx8379c_txd_hsd4p5_fwvga_video"
        if (prop(node, "compatible") != "huawei,y560" or
                prop(node, "lk2nd,dtb-files") != "msm8909-huawei-y560" or
                prop(node, "lk2nd,sd-mmc", "x") != "53444302" or
                prop(node, "lk2nd,match-panel", "x") or
                prop(panel, "compatible") != "huawei,hx8379c-txd-hsd4p5"):
            raise ValueError("Incorrect Y560-L01 board, panel or SD slot")
        tlmm = prop("/lk2nd-hw/gpio-tlmm", "phandle", "u")
        for name, pin, code in (("up", 90, 0x115), ("down", 91, 0x116)):
            path = f"{node}/gpio-keys/volume-{name}"
            if (prop(path, "gpios", "u") != f"{tlmm} {pin} 17" or
                    prop(path, "lk2nd,code", "u") != str(code)):
                raise ValueError(f"Incorrect volume-{name} definition")


def verify(data):
    if not 2048 <= len(data) <= 32 * 1024**2 or data[:8] != b"ANDROID!":
        raise ValueError("Invalid Android boot header or partition size")
    k, ka, ram, ra, sec, _, tags, pg, dt_size = struct.unpack_from("<9I", data, 8)
    if not k or (ka, ra, tags, pg) != (0x80008000, 0x81000000, 0x80000100, 2048):
        raise ValueError("Review boot layout against the L01 reference before continuing")
    pos = pg + sum((n + pg - 1) // pg * pg for n in (k, ram, sec))
    table = data[pos:pos + dt_size]
    if len(table) != dt_size or dt_size < 12 or table[:4] != b"QCDT":
        raise ValueError("Expected a complete QCDT table")
    version, count = struct.unpack_from("<II", table, 4)
    if version not in (2, 3):
        raise ValueError(f"Unsupported QCDT version {version}")
    words = {2: 6, 3: 10}[version]
    end = 12 + count * words * 4
    if end > len(table):
        raise ValueError("Truncated QCDT entries")
    matches = []
    for i in range(count):
        row = struct.unpack_from(f"<{words}I", table, 12 + i * words * 4)
        if row[:3] != (245, 0x1000B, 8):
            continue
        offset, size = row[-2:]
        blob = table[offset:offset + size]
        if offset < end or size < 40 or len(blob) != size or blob[:4] != b"\xd0\r\xfe\xed":
            raise ValueError("Malformed DTB entry")
        length = struct.unpack_from(">I", blob, 4)[0]
        if not 40 <= length <= size:
            raise ValueError("DTB entry length out of bounds")
        verify_board(blob[:length])
        matches.append(i)
        print(f"DTB entry {i} matches QCDT board ID (0xf5, 0x1000B, 8) for Y560-L01")
    if len(matches) != 1:
        raise ValueError("Expected exactly one MSM8909 QRD SKUC board entry for Y560-L01")
    print(f"Android header and QCDT v{version} checked. Candidate entries: {matches}.")
    print("Device detection, panel matching and RAM boot still require separate testing.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).read_bytes())

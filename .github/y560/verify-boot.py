"""Reject a generic or incorrectly packaged lk2nd Android boot image."""
import re
import struct
import subprocess
import sys
from pathlib import Path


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
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".dtb", delete=False) as tf:
            tf.write(blob[:length])
            tf_path = tf.name
        try:
            compat = subprocess.check_output(["fdtget", "-t", "s", tf_path, "/lk2nd/huawei-y560", "compatible"])
            if b"huawei,y560" not in compat:
                raise ValueError("Matching board entry lacks the Huawei compatible string")
        finally:
            os.unlink(tf_path)
        matches.append(i)
    if not matches:
        raise ValueError("Missing MSM8909 QRD SKUC board entry for Y560-L01")
    print(f"Android header and QCDT v{version} checked. Candidate entries: {matches}.")
    print("Device detection, panel matching and RAM boot still require separate testing.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).read_bytes())

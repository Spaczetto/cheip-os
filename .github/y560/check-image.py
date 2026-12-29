"""Inspect the ext2 boot partition in a regular image without mounting it."""
import json
from pathlib import Path
import re
import subprocess
import sys

image, work, dtb = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
if not image.is_file() or image.stat().st_size > 124735488 * 512:
    raise SystemExit("Expected a regular image fitting the reference SD card")
table = json.loads(subprocess.check_output(["sfdisk", "--json", image]))["partitiontable"]
if table["label"] != "dos" or table["sectorsize"] != 512 or len(table["partitions"]) != 2:
    raise SystemExit("Expected two MBR partitions and 512-byte sectors")
part, root = table["partitions"]
first, length = part["start"] * 512, part["size"] * 512
if not (0 < first and 16*1024**2 < length <= 1024**3 and
        first + length <= root["start"] * 512 < (root["start"] + root["size"]) * 512 <= image.stat().st_size):
    raise SystemExit("Invalid partition boundaries")
boot = work / "boot.ext2"
with image.open("rb") as src, boot.open("xb") as dst:
    src.seek(first)
    while length:
        block = src.read(min(length, 1024**2))
        if not block:
            raise SystemExit("Short boot partition")
        dst.write(block)
        length -= len(block)


def extract(path):
    if not re.fullmatch(r"/[a-zA-Z0-9_./+-]+", path) or ".." in path:
        raise ValueError(f"Unexpected extlinux path: {path!r}")
    result = subprocess.check_output(["debugfs", "-R", f"cat {path}", boot])
    if not result:
        raise ValueError(f"Missing boot file: {path}")
    return result


conf = extract("/extlinux/extlinux.conf").decode()
paths = {}
for key in ("linux", "initrd", "fdt"):
    matches = re.findall(rf"(?im)^[ \t]*{key}[ \t]+(\S+)[ \t]*$", conf)
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one explicit {key} entry")
    paths[key] = matches[0]
if Path(paths["fdt"]).name != dtb:
    raise SystemExit("extlinux points to a different device")
kernel = extract(paths["linux"])
if kernel[36:40] != b"\x18\x28\x6f\x01":
    raise SystemExit("Expected ARM zImage")
initrd = extract(paths["initrd"])
tree = extract(paths["fdt"])
if len(kernel) + len(initrd) + len(tree) >= 50 * 1024**2:
    raise SystemExit("Compressed inputs already exceed the default lk2nd memory budget")
(work / dtb).write_bytes(tree)
print("Boot files present. Before booting, verify decompressed kernel memory and reserved regions.")

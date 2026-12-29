"""Prepare or inspect a disposable regular image without mounting it."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

parser = argparse.ArgumentParser()
parser.add_argument("image", type=Path)
parser.add_argument("work", type=Path)
parser.add_argument("dtb", choices=["qcom-msm8909-huawei-y560.dtb"])
parser.add_argument("--prepare", action="store_true")
args = parser.parse_args()
image, work, dtb = args.image, args.work, args.dtb
if (image != work / "cheip-y560.img" or image.is_symlink() or not image.is_file()
        or image.stat().st_nlink != 1 or image.stat().st_size > 124735488 * 512):
    raise SystemExit("Expected a regular image fitting the reference SD card")
table = json.loads(subprocess.check_output(["sfdisk", "--json", image]))["partitiontable"]
if table["label"] != "dos" or table["sectorsize"] != 512 or len(table["partitions"]) != 2:
    raise SystemExit("Expected two MBR partitions and 512-byte sectors")
part, root = table["partitions"]
first, length = part["start"] * 512, part["size"] * 512
if not (0 < first and 16*1024**2 < length <= 1024**3 and
        first + length <= root["start"] * 512 < (root["start"] + root["size"]) * 512 <= image.stat().st_size):
    raise SystemExit("Invalid partition boundaries")
for partition, filesystem, label in ((part, "ext2", "pmOS_boot"), (root, "ext4", "pmOS_root")):
    info = subprocess.check_output([
        "blkid", "-p", "-o", "export", "-O", str(partition["start"] * 512),
        "-S", str(partition["size"] * 512), image
    ], text=True).splitlines()
    if f"TYPE={filesystem}" not in info or f"LABEL={label}" not in info:
        raise SystemExit(f"Expected {filesystem} with label {label}")

scratch = TemporaryDirectory(dir=work)
boot = Path(scratch.name) / "boot.ext2"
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


# These are the files installed at the root of pmOS_boot. Keep pmOS's
# label-based discovery in the initramfs; MMC numbers can change across boots.
config = "/extlinux/extlinux.conf"
expected = f"""default cheip-y560
label cheip-y560
    linux /vmlinuz
    initrd /initramfs
    fdt /{dtb}
    append earlycon console=ttyMSM0,115200
"""
if args.prepare:
    extract(config)
    replacement = Path(scratch.name) / "extlinux.conf"
    replacement.write_text(expected)
    for command in (f"rm {config}", f"write {replacement} {config}"):
        subprocess.run(["debugfs", "-w", "-R", command, boot], check=True)
    subprocess.run(["e2fsck", "-fn", boot], check=True)

conf = extract(config).decode()
if conf != expected:
    raise SystemExit("Unexpected extlinux configuration after read-back")
paths = {}
for key in ("linux", "initrd", "fdt"):
    matches = re.findall(rf"(?im)^[ \t]*{key}[ \t]+(\S+)[ \t]*$", conf)
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one explicit {key} entry")
    paths[key] = matches[0]
if Path(paths["fdt"]).name != dtb:
    raise SystemExit("extlinux points to a different device")
kernel = extract(paths["linux"])
if kernel != (work / "export/vmlinuz").read_bytes():
    raise SystemExit("Installed kernel differs from pmbootstrap export")
if kernel[36:40] != b"\x18\x28\x6f\x01":
    raise SystemExit("Expected ARM zImage")
initrd = extract(paths["initrd"])
tree = extract(paths["fdt"])
if tree != (work / "export/dtbs" / dtb).read_bytes():
    raise SystemExit("Installed DTB differs from the verified Huawei export")
if len(kernel) + len(initrd) + len(tree) >= 50 * 1024**2:
    raise SystemExit("Compressed inputs already exceed the default lk2nd memory budget")
if args.prepare:
    if boot.stat().st_size != part["size"] * 512:
        raise SystemExit("Unexpected size after editing boot filesystem")
    with boot.open("rb") as src, image.open("r+b") as dst:
        dst.seek(first)
        shutil.copyfileobj(src, dst, 1024**2)
else:
    (work / dtb).write_bytes(tree)
scratch.cleanup()
print("Boot files present. Before booting, verify decompressed kernel memory and reserved regions.")

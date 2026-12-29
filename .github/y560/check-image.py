"""Prepare or inspect a disposable regular image without mounting it."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

from sd_preview import check_layout, preview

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
ids = {}
for partition, filesystem, label in ((part, "ext2", "pmOS_boot"), (root, "ext4", "pmOS_root")):
    info = subprocess.check_output([
        "blkid", "-p", "-o", "export", "-O", str(partition["start"] * 512),
        "-S", str(partition["size"] * 512), image
    ], text=True).splitlines()
    if f"TYPE={filesystem}" not in info or f"LABEL={label}" not in info:
        raise SystemExit(f"Expected {filesystem} with label {label}")
    uid, = [line[5:] for line in info if line.startswith("UUID=")]
    if str(UUID(uid)) != uid or not UUID(uid).int or uid in ids.values():
        raise SystemExit("Expected distinct canonical filesystem UUIDs")
    ids[label] = uid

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


# Retain the package initramfs as an input only; the boot entry uses the
# allowlisted payload. Recompute it on read-back from the same package files.
settings = set(extract("/config").decode().splitlines())
for option in ("OVERLAY_FS", "TMPFS_XATTR", "DEVTMPFS", "EXT4_FS", "MMC_BLOCK",
               "MMC_SDHCI_MSM", "MSDOS_PARTITION", "FRAMEBUFFER_CONSOLE",
               "DRM_SIMPLEDRM", "QCOM_TSENS", "THERMAL", "BLK_DEV_INITRD"):
    if f"CONFIG_{option}=y" not in settings:
        raise SystemExit(f"Missing built-in {option}")
script = Path("devices/huawei-y560/sd/init").read_bytes()
archive = preview(extract("/initramfs"), script, ids["pmOS_boot"], ids["pmOS_root"])
preview_path = "/y560-preview.cpio"
config = "/extlinux/extlinux.conf"
expected = f"""default cheip-y560
label cheip-y560
    linux /vmlinuz
    initrd {preview_path}
    fdt /{dtb}
    append console=tty0 lk2nd.pass-simplefb pmos.boot_uuid={ids["pmOS_boot"]} pmos.root_uuid={ids["pmOS_root"]}
"""
if args.prepare:
    extract(config)
    replacement = Path(scratch.name) / "extlinux.conf"
    replacement.write_text(expected)
    cpio = Path(scratch.name) / "preview.cpio"
    cpio.write_bytes(archive)
    for command in (f"write {cpio} {preview_path}", f"rm {config}", f"write {replacement} {config}"):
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
if initrd != archive:
    raise SystemExit("Preview initramfs read-back mismatch")
check_layout(kernel, initrd, tree, extract("/System.map"))
if args.prepare:
    if boot.stat().st_size != part["size"] * 512:
        raise SystemExit("Unexpected size after editing boot filesystem")
    with boot.open("rb") as src, image.open("r+b") as dst:
        dst.seek(first)
        shutil.copyfileobj(src, dst, 1024**2)
else:
    (work / dtb).write_bytes(tree)
    header = [f"#define Y560_SD_RAM 0x{(0x82f00000-len(initrd)) & ~4095:08x}",
              f"#define Y560_SD_CPIO {len(initrd)}", "#ifndef Y560_SD",
              f"#define Y560_SD_KERNEL {len(kernel)}",
              f"#define Y560_SD_TREE {len(tree)}",
              f"#define Y560_SD_CONF {len(conf.encode())}"]
    for label, blob in (("kernel", kernel), ("cpio", initrd), ("tree", tree), ("conf", conf.encode())):
        data = blob if label == "conf" else sha256(blob).digest()
        header.append(f"static const unsigned char y560_{label}[] = {{" +
                      ",".join(str(v) for v in data) + "};")
    (work / "y560-sd.h").write_text("\n".join(header) + "\n#endif\n")
    (work / "sd-pins").write_text("\n".join(sha256(data).hexdigest()
                                            for data in (kernel, initrd, tree)) + "\n")
scratch.cleanup()
print("Preview boot files verified offline. Hardware handoff untested.")

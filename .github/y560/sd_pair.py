"""Reproduce the SD loader header using only validated build metadata."""
import json
from hashlib import sha256
from pathlib import Path
import re
import sys
from uuid import UUID


def touch_trial(data):
    if "trial" not in data:
        return False
    pair = {k: v for k, v in data.items() if k != "trial"}
    canonical = json.dumps(pair, sort_keys=True, separators=(",", ":")).encode()
    # Only the reviewed boot files and filesystem UUIDs from run 52605429243.
    if data["trial"] != "touch-v1" or sha256(canonical).hexdigest() != (
            "22daac5d4ac9969cd34d90cc5a6b586c2226e6eb7b0a57bd8aeb5a9f49743dd4"):
        raise ValueError("Unreviewed touch trial or SD pairing")
    return True


def config(boot, root):
    if boot == root or any(str(UUID(v)) != v or not UUID(v).int for v in (boot, root)):
        raise ValueError("Invalid filesystem UUIDs")
    return f"""default cheip-y560
label cheip-y560
    linux /vmlinuz
    initrd /y560-preview.cpio
    fdt /qcom-msm8909-huawei-y560.dtb
    append console=tty0 lk2nd.pass-simplefb pmos.boot_uuid={boot} pmos.root_uuid={root}
"""


def describe(boot, root, kernel, cpio, tree):
    data = {"boot": boot, "root": root}
    for label, blob in (("kernel", kernel), ("cpio", cpio), ("tree", tree)):
        data[label] = [len(blob), sha256(blob).hexdigest()]
    return data


def sections(data):
    if not isinstance(data, dict) or set(data) - {"trial"} != {"boot", "root", "kernel", "cpio", "tree"}:
        raise ValueError("Unexpected pairing metadata")
    touch_trial(data)
    blobs = {}
    for label, limit in (("kernel", 12 << 20), ("cpio", 2 << 20), ("tree", (2 << 20)-1)):
        if not isinstance(data[label], list) or len(data[label]) != 2:
            raise ValueError("Expected length and digest")
        size, digest = data[label]
        if type(size) is not int or not 0 < size <= limit or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid payload size or digest")
        blobs[label] = bytes.fromhex(digest)
    if len(set(blobs.values())) != 3 or data["cpio"][0] % 512:
        raise ValueError("Duplicate digest or unaligned newc")
    blobs["conf"] = config(data["boot"], data["root"]).encode()
    return blobs


def write_header(work, data):
    blobs = sections(data)
    header = [f"#define Y560_SD_RAM 0x{(0x82f00000-data['cpio'][0]) & ~4095:08x}",
              f"#define Y560_SD_CPIO {data['cpio'][0]}", "#ifndef Y560_SD",
              f"#define Y560_SD_KERNEL {data['kernel'][0]}",
              f"#define Y560_SD_TREE {data['tree'][0]}",
              f"#define Y560_SD_CONF {len(blobs['conf'])}"]
    for label, body in blobs.items():
        header.append(f"static const unsigned char y560_{label}[] = {{" +
                      ",".join(str(v) for v in body) + "};")
    (work / "y560-sd.h").write_text("\n".join(header) + "\n#endif\n")
    (work / "sd-pair.json").write_text(json.dumps(data))


def verify(work):
    data = json.loads((work / "sd-pair.json").read_text())
    loader = (work / "lk2nd-y560-sd.img").read_bytes()
    if any(loader.count(section) != 1 for section in sections(data).values()):
        raise ValueError("Unexpected SD binding")
    touch = touch_trial(data)
    if any((marker in loader) != touch for marker in
           (b" Touch SD ", b"TOUCH / DT", b"focaltech,ft6236", b"/soc@0/i2c@78b9000/touchscreen@38")):
        raise ValueError("Unexpected touch configuration")
    if (b" Cheip SD " in loader) == touch:
        raise ValueError("Unexpected SD menu")
    for marker in (b"Y560: DISCONNECT USB", b"mmc2p0", b"MDP continuous splash detected",
                   b"Continuous splash not detected", b"POWER RECHECK", b"SD / PARTITION"):
        if marker not in loader:
            raise ValueError(f"Missing loader code: {marker!r}")
    asm = (work / "arm.txt").read_text()
    init = asm.partition("<aboot_init>:\n")[2].split("\n\n", 1)[0]
    required = ["lk2nd_init", "target_display_init", "display_fastboot_menu"]
    calls = re.findall(r"\s(?:blx?|b)(?:\.w)?\s+[0-9a-f]+ <(\w+)>", init)
    if [name for name in calls if name in required] != required or any(
            f"<{name}>" in init for name in ("fastboot_init", "boot_linux_from_mmc", "boot_linux_from_flash")):
        raise ValueError("Unexpected aboot display order or boot fallback")
    print("Verified display initialization before menu, continuous splash and SD binding")


if __name__ == "__main__":
    mode, directory = sys.argv[1:]
    if mode == "prepare":
        write_header(Path(directory), json.loads(sys.stdin.read()))
    elif mode == "verify":
        verify(Path(directory))
    else:
        raise SystemExit("Expected prepare or verify")

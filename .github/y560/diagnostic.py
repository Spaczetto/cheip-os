"""Package and recheck the Y560 RAM-only experiment. Never run ARM code here."""
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

KERNEL, TAGS, RAM, SPLASH = 0x80008000, 0x82500000, 0x82700000, 0x83000000
CMDLINE = (b"lk2nd.pass-simplefb clk_ignore_unused pd_ignore_unused regulator_ignore_unused "
           b"console=tty0 consoleblank=0 loglevel=3 maxcpus=1 rdinit=/init panic=5")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def config(bundle, diag):
    actual = (bundle / "kernel.config").read_text().splitlines()
    for line in (diag / "ram.config").read_text().splitlines():
        if line.startswith("CONFIG_"):
            require(line in actual, "Missing " + line)
        elif line.startswith("# CONFIG_"):
            key = line.split()[1]
            require(not any(s.startswith(key + "=") for s in actual), "Unexpected " + key)
    require("CONFIG_CMDLINE=\"\"" in actual and "CONFIG_AUTO_ZRELADDR=y" in actual,
            "Review kernel address or command line")


def tree(bundle):
    dtb = bundle / "ram.dtb"

    def prop(node, key, kind="s"):
        return subprocess.check_output(["fdtget", "-t", kind, dtb, node, key], text=True).strip()

    require(prop("/", "compatible") == "huawei,y560 qcom,msm8909", "Wrong board")
    pmic = "/soc@0/spmi@200f000/pmic@"
    disabled = ["/smd/rpm/rpm-requests/pm8909-regulators"]
    disabled += [pmic + suffix for suffix in ("0/charger@1000", "0/extcon@1300", "0/vm-bms@4000",
                                               "1/pwm", "1/vibrator@c000")]
    disabled += ["/soc@0/" + name for name in (
        "sdhci@7824000", "sdhci@7864000", "i2c@78b5000", "i2c@78b9000", "usb@78d9000",
        "remoteproc@4080000", "remoteproc@a21b000")]
    for node in disabled:
        require(prop(node, "status") == "disabled", "Unexpected peripheral: " + node)
    for node in ("/chosen", "/reserved-memory"):
        for key in ("#address-cells", "#size-cells"):
            require(prop(node, key, "u") == "1", "Unexpected address format")
    for cpu in ("cpu0-2", "cpu1-3"):
        zone = f"/thermal-zones/{cpu}-thermal"
        for trip, kind, value in [("trip-point0", "passive", "85000"), ("cpu_crit", "critical", "100000")]:
            path = zone + "/trips/" + trip
            require(prop(path, "type") == kind and prop(path, "temperature", "u") == value, zone)
    text = subprocess.check_output(["dtc", "-q", "-I", "dtb", "-O", "dts", dtb], text=True)
    require(not re.search(r"simple-framebuffer|backlight|mpp2-state|touchscreen@|btc-disabled|"
                          r"fast-charge-safe|bootargs|linux,initrd-", text), "Unexpected DT property")


def pad(data, alignment):
    return data + bytes(-len(data) % alignment)


def archive(init):
    require(init[:6] == b"\x7fELF\x01\x01" and struct.unpack_from("<HH", init, 16) == (2, 40),
            "Expected ARM ELF32 executable")
    off, = struct.unpack_from("<I", init, 28)
    step, count = struct.unpack_from("<HH", init, 42)
    kinds = [struct.unpack_from("<I", init, off + i * step)[0] for i in range(count)]
    require(1 in kinds and not {2, 3}.intersection(kinds), "PID 1 must be static")
    entries = [(b"dev", 0o40755, b""), (b"dev/console", 0o20600, b""),
               (b"sys", 0o40555, b""), (b"init", 0o100755, init), (b"TRAILER!!!", 0, b"")]
    result = b""
    for ino, (name, mode, body) in enumerate(entries, 1):
        major, minor = (5, 1) if name == b"dev/console" else (0, 0)
        fields = (ino, mode, 0, 0, 1, 0, len(body), 0, 0, major, minor, len(name) + 1, 0)
        header = b"070701" + b"".join(b"%08x" % value for value in fields)
        result += pad(header + name + b"\0", 4) + pad(body, 4)
    return pad(result, 512)


def symbols(elf):
    output = subprocess.check_output(["llvm-nm", "-n", elf], text=True)
    return {name: int(addr, 16) for addr, name in re.findall(
        r"^([0-9a-fA-F]+)\s+\S\s+(\S+)$", output, re.M)}


def measurements():
    stub = symbols("arch/arm/boot/compressed/vmlinux")
    kernel = symbols("vmlinux")
    return {"stub_end": stub["_end"] - stub["_start"],
            "reloc": stub["reloc_code_end"] - stub["restart"],
            "kernel_end": kernel["_end"] - kernel["_text"],
            "image_bytes": Path("arch/arm/boot/Image").stat().st_size}


def layout(z, dtb, cpio, sizes):
    magic, start, end, order, marker, table = struct.unpack_from("<6I", z, 0x24)
    require((magic, start, end, order, marker) == (0x016f2818, 0, len(z), 0x04030201, 0x45454545),
            "Unexpected ARM zImage header or appended DTB offset")
    words, tag, piggy, bss, offset, heap = struct.unpack_from("<6I", z, table)
    require((words, tag, offset, heap) == (6, 0x5a534c4b, 0x8000, 65536), "Bad zImage table")
    inflated, = struct.unpack_from("<I", z, piggy)
    require(inflated == sizes["image_bytes"] and 0 < inflated < TAGS - KERNEL, "Image size")
    for pos in re.finditer(b"\x1f\x8b\x08", z[:piggy]):
        try:
            data = zlib.decompress(z[pos.start():piggy + 4], 31)
        except zlib.error:
            continue
        if len(data) == inflated and b"Linux version 6.12.1" in data:
            break
    else:
        raise ValueError("Invalid kernel gzip stream")
    require(struct.unpack_from(">II", dtb) == (0xd00dfeed, len(dtb)) and len(dtb) <= 0x100000,
            "DTB size or growth allowance")
    require(0 < sizes["reloc"] < 65536 and len(z) <= sizes["stub_end"] < TAGS - KERNEL,
            "Unexpected decompressor symbols")
    # ARM head.S: include a whole relocated stub, BSS, alignment, stack,
    # heap and an extra 64 KiB guard. Count kernel BSS conservatively too.
    code = max(inflated + bss, sizes["kernel_end"])
    high = KERNEL + code + sizes["reloc"] + 512 + sizes["stub_end"] + 4096 + heap + 65536
    require(KERNEL + len(pad(z + dtb, 2048)) < TAGS and high <= TAGS - 0x100000,
            "Insufficient clearance before tags")
    require(TAGS + 0x200000 == RAM and RAM + len(pad(cpio, 2048)) <= SPLASH - 0x100000,
            "Insufficient clearance before display")
    return dict(sizes, inflated=inflated, bss=bss, heap=heap, zimage=len(z), dtb=len(dtb),
                high_bound=hex(high), pre_dtb_margin=TAGS - high, cpio=len(cpio),
                ramdisk_end=hex(RAM + len(cpio)), pre_splash_margin=SPLASH - RAM - len(pad(cpio, 2048)))


def package(bundle, write):
    z = (bundle / "zImage").read_bytes()
    dtb = (bundle / "ram.dtb").read_bytes()
    cpio = archive((bundle / "init").read_bytes())
    report = bundle / "layout.json"
    sizes = measurements() if write else json.loads(report.read_text())
    info = layout(z, dtb, cpio, sizes)
    print(json.dumps(info, indent=2))
    blob = z + dtb
    header = struct.pack("<8s10I16s512s", b"ANDROID!", len(blob), KERNEL, len(cpio), RAM,
                         0, 0, TAGS, 2048, 0, 0, b"Y560-RAM", CMDLINE)
    image = pad(header, 2048) + pad(blob, 2048) + pad(cpio, 2048)
    require(len(image) < 0x1000000, "Oversized diagnostic")
    digest = sha256(image).digest()
    guard = (f"#define Y560_SIZE {len(image)}u\n#define Y560_CPIO {len(cpio)}u\n"
             "static const unsigned char y560_sha256[] = {"
             + ",".join(str(x) for x in digest) + "};\n").encode()
    for name, content in [("linux-ram.img", image), ("y560-payload.h", guard),
                          ("layout.json", (json.dumps(info, indent=2) + "\n").encode())]:
        if write:
            (bundle / name).write_bytes(content)
        else:
            require((bundle / name).read_bytes() == content, "Mismatch: " + name)
    if not write:
        loader = (bundle / "lk2nd-ram.img").read_bytes()
        require(digest in loader and b"y560:display" in loader and b"RAM diagnostic only" in loader,
                "Unpaired diagnostic loader")


if __name__ == "__main__":
    _, action, folder, device = sys.argv
    bundle = Path(folder)
    require(action in ("config", "tree", "pack", "verify"), "Unknown action")
    config(bundle, Path(device))
    if action != "config":
        tree(bundle)
    if action in ("pack", "verify"):
        package(bundle, action == "pack")

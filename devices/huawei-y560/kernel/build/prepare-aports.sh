#!/usr/bin/env bash
# Apply once to a disposable checkout of the pinned Nura packages.
set -euo pipefail
python3 - "$1/device/testing" "$2/devices/huawei-y560/kernel" <<'PY'
from hashlib import sha512
from pathlib import Path
import re
import sys

ports, source = map(Path, sys.argv[1:])
kernel = ports / "linux-postmarketos-qcom-msm8916"
device = ports / "device-qcom-msm8909"
cfg = kernel / "config-postmarketos-qcom-msm8916.armv7"
info = device / "deviceinfo"
patch = source / "0001-huawei-y560-dts.patch"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"Unexpected Nura package input: {old!r}")
    return text.replace(old, new)


def checksum(path):
    return f"{sha512(path.read_bytes()).hexdigest()}  {path.name}\n"


k = (kernel / "APKBUILD").read_text()
d = (device / "APKBUILD").read_text()
if checksum(cfg) not in k or checksum(info) not in d:
    raise SystemExit("Unverified base config or deviceinfo")

# The early read-only root needs OverlayFS before modules are available.
old_cfg = checksum(cfg)
cfg.write_text(replace_once(cfg.read_text(), "\nCONFIG_OVERLAY_FS=m\n", "\nCONFIG_OVERLAY_FS=y\n"))
k = replace_once(k, old_cfg, checksum(cfg))
# Do not silently drop a requirement or refresh checksums of remote sources.
settings = set(cfg.read_text().splitlines())
for option in (source / "config-additions").read_text().splitlines():
    if option and not option.startswith("#"):
        if not re.fullmatch(r"CONFIG_[A-Za-z0-9_]+=[ym]", option) or option not in settings:
            raise SystemExit(f"Review the ARMv7 kernel config: {option}")

k = replace_once(k, "\npkgrel=7\n", "\npkgrel=9\n")
anchor = "0001-kbuild-Add-fno-builtin-wcslen.patch\n"
k = replace_once(k, "\t" + anchor, "\t" + anchor + f"\t{patch.name}\n")
k = replace_once(k, "  " + anchor, "  " + anchor + checksum(patch))
d = replace_once(d, "\npkgrel=0\n", "\npkgrel=1\n")
old = checksum(info)
updated = replace_once(info.read_text(),
    'deviceinfo_dtb="qcom-msm8*05-* qcom-msm8*09-* qcom-msm8*16-*"',
    'deviceinfo_dtb="qcom-msm8909-huawei-y560"')

# No generic Adreno/WLAN blobs, persist lookup or firmware mounts in this build.
for package in ("firmware-qcom-adreno-a300", "firmware-qcom-db410c-wcnss-nv",
                "msm-firmware-loader"):
    d = replace_once(d, f"\t{package}\n", "")
start = d.index("\n\t# HACK: For devices that don't have a nv file")
d = d[:start] + d[d.index("\n}", start):]
d = replace_once(d, old, f"{sha512(updated.encode()).hexdigest()}  deviceinfo\n")

(kernel / patch.name).write_bytes(patch.read_bytes())
(kernel / "APKBUILD").write_text(k)
info.write_text(updated)
(device / "APKBUILD").write_text(d)
print("Prepared Y560-only ARMv7 device and kernel packages")
PY

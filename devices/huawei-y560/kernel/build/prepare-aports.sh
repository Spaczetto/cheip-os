#!/usr/bin/env bash
# prepare-aports.sh - Prepare pmaports for Huawei Y560-L01 kernel build.
#
# Called by image.sh with:
#   $1 = pmaports directory
#   $2 = cheip-os port tree directory
#
# This script:
#   1. Copies the Y560 DTB patch into the kernel package directory
#   2. Adds the patch to the kernel APKBUILD source list and sha512sums
#   3. Updates deviceinfo_dtb to include the Y560 DTB name
#
# pmbootstrap checksum is run separately by image.sh to compute real checksums.
set -euo pipefail

ports=$1
root=$2
dev=$root/devices/huawei-y560

kdir=$ports/device/testing/linux-postmarketos-qcom-msm8916
ddev=$ports/device/testing/device-qcom-msm8909

# 1. Copy the Y560 DTB patch into the kernel package directory
cp "$dev/kernel/0001-huawei-y560-dts.patch" "$kdir/0001-huawei-y560-dts.patch"

# 2. Add the patch to the kernel APKBUILD source list and sha512sums
python3 - "$kdir/APKBUILD" <<'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text()

# Add patch to source list
old_source = "\t0001-kbuild-Add-fno-builtin-wcslen.patch\n"
new_source = "\t0001-kbuild-Add-fno-builtin-wcslen.patch\n\t0001-huawei-y560-dts.patch\n"
assert old_source in s, "source pattern not found in APKBUILD"
s = s.replace(old_source, new_source, 1)

# Add placeholder sha512sum for the patch (pmbootstrap checksum will compute the real one)
old_sha_line = "2a5c20bd9da57e42767fa70eb1aa27623e4013b5dadc3f35508e1497fb4bfd53d8775c372eea8c4d95bd12eff43f23c7a4acfb219313dcb7915643804fc73cb2  0001-kbuild-Add-fno-builtin-wcslen.patch\n"
new_sha_line = old_sha_line + "0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000  0001-huawei-y560-dts.patch\n"
assert old_sha_line in s, "sha512sums pattern not found in APKBUILD"
s = s.replace(old_sha_line, new_sha_line, 1)

p.write_text(s)
print("kernel APKBUILD updated with Y560 DTB patch")
PY

# 3. Update deviceinfo_dtb to include Y560 DTB name
python3 - "$ddev/deviceinfo" <<'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text()

old = 'deviceinfo_dtb="qcom-msm8*05-* qcom-msm8*09-* qcom-msm8*16-*"'
new = 'deviceinfo_dtb="qcom-msm8*05-* qcom-msm8*09-* qcom-msm8*16-* qcom-msm8909-huawei-y560-*"'
assert old in s, "deviceinfo_dtb pattern not found"
s = s.replace(old, new, 1)

p.write_text(s)
print("deviceinfo updated with Y560 DTB name")
PY

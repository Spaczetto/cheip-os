#!/usr/bin/env bash
# Sourced by build.sh in the disposable GitHub runner only.
[[ ${GITHUB_ACTIONS:-} == true && ${TARGET:-} == image && ${ALLOW_SETUP:-} == true ]] || exit 1
if [[ $SAVE_ARTIFACTS == true ]]; then
    recipient=$(jq -er '.inputs.image_recipient | select(test("^age1[a-z0-9]{58}$"))' "$GITHUB_EVENT_PATH")
    age -r "$recipient" </dev/null >/dev/null
fi
ports=$work/pmaports
pmb=$work/pmbootstrap
checkout https://gitlab.nura.eco/nura/pmbootstrap.git "$pmb_rev" "$pmb"
checkout https://gitlab.nura.eco/nura/pmaports.git "$ports_rev" "$ports"
export PMB_CHANNELS_CFG="$ports/channels.cfg"
python3 tools/patch_pmbootstrap.py "$pmb"
export XDG_CONFIG_HOME="$work/config"
mkdir -p "$work/bin" "$work/state" "$XDG_CONFIG_HOME"
# The pinned pmbootstrap requires its work version even for a fresh empty directory.
printf '9\n' > "$work/state/version"
ln -s "$pmb/pmbootstrap.py" "$work/bin/pmbootstrap"
export PATH="$work/bin:$PATH"
cat > "$XDG_CONFIG_HOME/pmbootstrap_v3.cfg" <<EOF
[pmbootstrap]
aports = $ports
work = $work/state
user = cheip
hostname = cheip-y560
device = qcom-msm8909
boot_size = 512
service_manager = openrc
ssh_keys = False
EOF
[[ $(pmbootstrap config device) == qcom-msm8909 ]]

# The device hook adds the same numbered patches and config used in the
# standalone kernel build to the pinned Nura APKBUILD and selects only Y560.
bash "$dev/kernel/build/prepare-aports.sh" "$ports" "$root"
kdir=$ports/device/testing/$kernel_pkg
grep -qx 'pkgver=6.12.1' "$kdir/APKBUILD"
grep -Fq 'qcom-msm8909-huawei-y560' "$ports/device/testing/device-qcom-msm8909/deviceinfo"
for patch in "$dev"/kernel/[0-9][0-9][0-9][0-9]-*.patch; do
    cmp "$patch" "$kdir/$(basename "$patch")"
    grep -Fq "$(basename "$patch")" "$kdir/APKBUILD"
done
# The device hook already updates just the changed local checksums. Retain
# the pinned upstream digest and prefill pmbootstrap's distfiles bind mount.
tarball=$kernel_pkg-v6.12.1-msm8916.tar.gz
dist=$work/state/cache_distfiles
mkdir -p "$dist"
digest=e46fecfdab77f26c5127ddfd057d31bdf441da7fbf233cd574b396e762ea8992af65f577c595bab6761d1d339016733eb3ab652bf3a221e8b1f6bad4aa6adef5
grep -Fxq "$digest  $tarball" "$kdir/APKBUILD"
curl --fail --location --silent --show-error --retry 3 --retry-all-errors \
    --connect-timeout 20 --max-time 300 --proto '=https' \
    https://codeload.github.com/msm8916-mainline/linux/tar.gz/refs/tags/v6.12.1-msm8916 \
    -o "$dist/$tarball.part"
printf '%s  %s\n' "$digest" "$dist/$tarball.part" | sha512sum -c
mv "$dist/$tarball.part" "$dist/$tarball"
chmod 0644 "$dist/$tarball"
if ! pmbootstrap build --force --arch armv7 "$kernel_pkg" device-qcom-msm8909; then
    # No raw chroot logs in public artifacts. Only report known failure types.
    if [[ -r $work/state/log.txt ]]; then
        grep -Eio 'checksum mismatch|verification failed|bad checksum|no space left on device|temporary error|connection (reset|timed out)|could not resolve host|HTTP error [0-9]+|unable to select packages|permission denied|kconfigcheck failed' \
            "$work/state/log.txt" | sort -iu || true
    fi
    exit 1
fi

# Use the project's ARMv7 cross-build and the software-capable device feature.
ver=$(tr -d '[:space:]' < RELEASE)
[[ $ver =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
sed -i "0,/^version = .*/s//version = \"$ver\"/" shell/Cargo.toml
export CHEIP_ARCH=armv7 CHEIP_FEATURES=device
rustup target add armv7-unknown-linux-musleabihf
# Reuse the apk.static that pmbootstrap verified, with its pinned Alpine keys.
[[ -x $work/state/apk.static ]]
mkdir -p "$work/sysroot/etc/apk/keys"
cp "$pmb"/pmb/data/keys/alpine-*.rsa.pub "$work/sysroot/etc/apk/keys/"
sed -e '/^curl /d' -e 's@/tmp/sbin/apk.static@"$PMB_APK"@' \
    -e 's/ --allow-untrusted / /' scripts/cross-sysroot.sh > "$work/sysroot.sh"
grep -q '^sudo "\$PMB_APK" ' "$work/sysroot.sh"
if grep -q -- '--allow-untrusted' "$work/sysroot.sh"; then exit 1; fi
PMB_APK="$work/state/apk.static" sh "$work/sysroot.sh" "$work/sysroot"
mkdir -p prebuilt
sh scripts/cross-shell.sh "$work/sysroot" prebuilt/cheip-shell-armv7 strip
cp "$ci/cheip-shell.initd" system/cheip-shell.initd
git add -f -- prebuilt/cheip-shell-armv7 shell/Cargo.toml shell/Cargo.lock system/cheip-shell.initd
# pmaports-cheip.sh archives HEAD. This commit exists only on the runner.
git -c user.name=CI -c user.email=ci@example.invalid commit -m "Stage ARMv7 shell for packaging"
sh scripts/pmaports-cheip.sh "$ports"

# Keep test images separate from official updates. pmbootstrap signs local
# packages with its own ephemeral key. No GitHub secrets or SSH service.
ui=$ports/cheip/postmarketos-ui-cheip
cat > "$ui/postmarketos-ui-cheip.post-install" <<'EOF'
#!/bin/sh
set -e
sed -i 's/^tty1::/#tty1::/' /etc/inittab
rc-update add cheip-shell default
EOF
printf '#!/bin/sh\nexit 0\n' > "$ports/cheip/cheip-shell/cheip-shell.post-install"
sed -i 's/ waydroid / /' "$ui/APKBUILD"
sed -i '/keys\/claude-dev.pub/d; /system\/cheip-remote /d; /firmware\/WCNSS_/d;
    /system\/cheip-\(charge\|bootcheck\|firmware\|usb\|bootfix\|apk-hook\)/d;
    /system\/cheip.doas.conf/d;
    s/ dropbear / /; s/ cloud-utils-growpart / /;
    /if \[ "\$CARCH" = armv7 \]; then/,/^[[:space:]]*fi$/d;
    /for f in a330_pm4.fw/,/^[[:space:]]*done$/d' "$ports/cheip/cheip-shell/APKBUILD"
sh -n "$ports/cheip/cheip-shell/APKBUILD"
openssl genrsa -out "$work/test-signing.rsa" 2048
openssl rsa -in "$work/test-signing.rsa" -pubout -out "$ui/cheip-os.rsa.pub"
pmbootstrap checksum postmarketos-ui-cheip cheip-shell
pmbootstrap build --arch armv7 cheip-shell postmarketos-ui-cheip
password=$(openssl rand -hex 24)
echo "::add-mask::$password"
pmbootstrap -y install --no-split --no-sparse --filesystem ext4 --no-sshd --password "$password"
unset password
pmbootstrap export "$work/export"
image=$work/cheip-y560.img
[[ -f $work/export/qcom-msm8909.img ]]
cp --sparse=always "$work/export/qcom-msm8909.img" "$image"
validate_dtb "$work/export/dtbs/$dtb"
python3 "$ci/check-image.py" "$image" "$work" "$dtb" --prepare
python3 "$ci/check-image.py" "$image" "$work" "$dtb"
validate_dtb "$work/$dtb"
# Pair the SD image with a dedicated temporary loader. No generic SD writer,
# Android fallback, second Fastboot server or automatic boot timer.
checkout https://github.com/msm8916-mainline/lk2nd.git "$lk_rev" "$work/lk"
(
    cd "$work/lk"
    git apply "$dev/boot/0001-huawei-y560-lk2nd.patch" "$dev/sd/sd-only.patch"
    cp "$work/y560-sd.h" "$dev/diagnostic/y560-guard.h" app/aboot/
    cp "$dev/sd/y560-power.c" "$dev/power/observer.h" app/aboot/
    make -j"$(nproc)" TOOLCHAIN_PREFIX=arm-none-eabi- LK2ND_FORCE_FASTBOOT=1 \
        LK2ND_BOOT_MEM_SIZE=0x02f00000 LK2ND_DISPLAY=cont-splash lk2nd-msm8909
    cp build-lk2nd-msm8909/lk2nd.img "$work/lk2nd-y560-sd.img"
    python3 "$ci/verify-boot.py" "$work/lk2nd-y560-sd.img"
    python3 - "$work" <<'PY'
from pathlib import Path
import sys
work = Path(sys.argv[1])
loader = (work / "lk2nd-y560-sd.img").read_bytes()
pins = (work / "sd-pins").read_text().splitlines()
if len(set(pins)) != 3 or any(loader.count(bytes.fromhex(pin)) != 1 for pin in pins):
    raise SystemExit("Missing or repeated SD payload digest in the loader")
if b"Y560: DISCONNECT USB" not in loader or b"mmc2p0" not in loader:
    raise SystemExit("Missing SD-only menu or partition check")
PY
)
(cd "$work" && sha256sum cheip-y560.img) > "$out/sd-image.sha256"
if [[ $SAVE_ARTIFACTS == true ]]; then
    # Artifact downloads on a public fork are public. Keep all plaintext in work.
    archive=cheip-y560.img.xz.age
    (cd "$work" && sha256sum lk2nd-y560-sd.img) > "$out/sd-loader.sha256"
    age -r "$recipient" -o "$out/lk2nd-y560-sd.img.age" "$work/lk2nd-y560-sd.img"
    xz -T2 -6 -c "$image" | age -r "$recipient" -o "$work/$archive"
    [[ $(( $(stat -c %s "$work/$archive") + $(stat -c %s "$out/lk2nd-y560-sd.img.age") )) -le 440401920 ]] || {
        echo "Encrypted image exceeds the 420 MiB storage cap." >&2
        exit 1
    }
    mv "$work/$archive" "$out/"
fi

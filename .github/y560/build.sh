#!/usr/bin/env bash
# Only CI runs builds. The check target is also usable locally from the port tree.
set -euo pipefail
ci=$(cd "$(dirname "$0")" && pwd)
cd "${PORT_DIR:-port}"
python3 "$ci/check.py" "$TARGET"
[[ $TARGET != check ]] || exit 0
if [[ ${GITHUB_ACTIONS:-} != true || ${GITHUB_REPOSITORY:-} != Spaczetto/cheip-os ||
      ${GITHUB_REF:-} != refs/heads/main || ${ALLOW_SETUP:-} != true ]]; then
    echo "Builds require explicit runner setup approval in the fork." >&2
    exit 1
fi

root=$PWD
dev=$root/devices/huawei-y560
out=$GITHUB_WORKSPACE/out
work=$(mktemp -d "$RUNNER_TEMP/y560.XXXXXXXX")
lk_rev=de1b35f4bf19b2ea47339fa30e2fd54ca4d0cfca
linux_rev=1728ab7f6075ea66a7ad1400791c826b9f01f8c3
ports_rev=ab4399185192676919fafa55a2e2a30a4833ddf9
pmb_rev=1766d7e3661764f159cc9d9dc01f9ea8747582e0
dtb=qcom-msm8909-huawei-y560.dtb
kernel_pkg=linux-postmarketos-qcom-msm8916
printf 'lk2nd=%s\nlinux=%s\npmaports=%s\npmbootstrap=%s\n' \
    "$lk_rev" "$linux_rev" "$ports_rev" "$pmb_rev" > "$GITHUB_WORKSPACE/logs/sources.txt"

checkout() {
    local url=$1 rev=$2 dir=$3
    git clone --no-tags "$url" "$dir"
    git -C "$dir" checkout -q --detach "$rev"
    [[ $(git -C "$dir" rev-parse HEAD) == "$rev" ]]
}

validate_dtb() {
    local compatible pmic=/soc@0/spmi@200f000/pmic@0
    compatible=$(fdtget -t s "$1" / compatible)
    [[ " $compatible " == *" huawei,y560 "* && " $compatible " == *" qcom,msm8909 "* ]]
    [[ $(fdtget -t s "$1" /soc@0/sdhci@7824000 status) == disabled ]]
    [[ $(fdtget -t s "$1" /soc@0/sdhci@7864000 status) == okay ]]
    [[ $(fdtget -t s "$1" "$pmic/charger@1000" status) == disabled ]]
    [[ $(fdtget -t s "$1" "$pmic/extcon@1300" status) == okay ]]
    for node in "$pmic/vm-bms@4000" /soc@0/spmi@200f000/pmic@1/pwm \
                /backlight /chosen/framebuffer@83200000 /soc@0/usb@78d9000; do
        [[ $(fdtget -t s "$1" "$node" status) == disabled ]]
    done
    dtc -q -I dtb -O dts "$1" > "$work/verified.dts"
    if grep -Eq 'qcom,btc-disabled|qcom,fast-charge-safe-(current|voltage)' "$work/verified.dts"; then
        echo "Refusing an unreviewed charger configuration." >&2
        exit 1
    fi
}

common=(device-tree-compiler libfdt-dev)
case $TARGET in
    bootloader) packages=(gcc-arm-none-eabi) ;;
    power|sd-loader) packages=(gcc-arm-none-eabi age) ;;
    therm-check) packages=(gcc-arm-linux-gnueabihf libc6-dev-armhf-cross clang lld llvm bc bison flex libssl-dev libelf-dev) ;;
    diagnostic) packages=(gcc-arm-none-eabi gcc-arm-linux-gnueabihf linux-libc-dev-armhf-cross
                          clang lld llvm bc bison flex libssl-dev libelf-dev age) ;;
    dtb|kernel) packages=(gcc-arm-linux-gnueabihf clang lld llvm bc bison flex libssl-dev libelf-dev dwarves zstd lz4) ;;
    image) packages=(kpartx openssl xz-utils fdisk e2fsprogs age gcc-arm-none-eabi libzstd1) ;;
    *) exit 2 ;;
esac
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends "${common[@]}" "${packages[@]}"
export LC_ALL=C
fetch_config() {
    local cfg=config-postmarketos-qcom-msm8916.armv7 url
    url="https://gitlab.nura.eco/api/v4/projects/226/repository/files/device%2Ftesting%2F${kernel_pkg}%2F${cfg}/raw?ref=$ports_rev"
    curl --fail --retry 2 --location --silent --show-error "$url" -o "$work/base.config"
    echo "e214ff15285f90e1978c68a1872371b7b44db0f65afd347eeb87ba0a237ee6fa46d2280c72efa2ccf6d055e0d4ddb9cb5e00242c5bb44955a13e3c6db6b53d95  $work/base.config" | sha512sum -c
}
case $TARGET in
    bootloader)
        set -x
        checkout https://github.com/msm8916-mainline/lk2nd.git "$lk_rev" "$work/lk"
        cd "$work/lk"
        git apply --check "$root/lk/cheip-sd.patch"
        git apply "$root/lk/cheip-sd.patch"
        for patch in "$dev"/boot/[0-9][0-9][0-9][0-9]-*.patch; do
            git apply "$patch"
        done
        grep -F '"huawei,y560"' lk2nd/device/dts/msm8909/msm8909-huawei-y560.dts
        make -j"$(nproc)" TOOLCHAIN_PREFIX=arm-none-eabi- LK2ND_FORCE_FASTBOOT=1 \
            LK2ND_DISPLAY=cont-splash lk2nd-msm8909
        img=build-lk2nd-msm8909/lk2nd.img
        python3 "$ci/verify-boot.py" "$img"
        cp "$img" "$out/lk2nd-huawei-y560.img"
        set +x
        ;;
    dtb|kernel)
        checkout https://github.com/msm8916-mainline/linux.git "$linux_rev" "$work/linux"
        cd "$work/linux"
        for patch in "$dev"/kernel/[0-9][0-9][0-9][0-9]-*.patch; do
            git apply "$patch"
        done
        export ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf-
        if [[ $TARGET == dtb ]]; then
            make -j"$(nproc)" multi_v7_defconfig
            make -j"$(nproc)" "qcom/$dtb"
            validate_dtb "arch/arm/boot/dts/qcom/$dtb"
            cp "arch/arm/boot/dts/qcom/$dtb" "$out/"
        elif [[ $TARGET == kernel ]]; then
            export LLVM=1
            fetch_config
            scripts/kconfig/merge_config.sh -m "$work/base.config" "$dev/kernel/config-additions"
            make olddefconfig
            for flag in ARM CPU_V7 ARCH_QCOM THERMAL; do grep -qx "CONFIG_$flag=y" .config; done
            while IFS= read -r option; do
                [[ $option == CONFIG_* ]] || continue
                grep -Fxq "$option" .config || { echo "Missing setting: $option"; exit 1; }
            done < "$dev/kernel/config-additions"
            make -j"$(nproc)" zImage modules
            make INSTALL_MOD_PATH="$work/modules" INSTALL_MOD_STRIP=1 modules_install
            cp arch/arm/boot/zImage "$out/"
            cp .config "$out/kernel.config"
            tar --exclude=build --exclude=source -C "$work/modules" -cJf "$out/modules.tar.xz" lib/modules
        fi
        ;;
    image)
        # Use the same pinned upstream tree and patch series for the Nura package.
        source "$ci/image.sh"
        ;;
    diagnostic)
        source "$ci/diagnostic.sh"
        ;;
    power)
        source "$ci/power.sh"
        ;;
    sd-loader)
        source "$ci/sd-loader.sh"
        ;;
    therm-check)
        source "$ci/therm-check.sh"
        ;;
esac
cd "$out"
cp "$GITHUB_WORKSPACE/logs/"{sources,port-revision,ci-revision}.txt .
printf 'Unofficial Huawei Y560-L01 engineering build. Hardware compatibility unverified.\n' > NOTICE.txt
sha256sum -- * > SHA256SUMS
sha256sum -c SHA256SUMS

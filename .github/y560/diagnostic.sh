#!/usr/bin/env bash
# Sourced by build.sh in the approved temporary runner.
[[ ${GITHUB_ACTIONS:-} == true && $TARGET == diagnostic && $ALLOW_SETUP == true ]] || exit 1
if [[ $SAVE_ARTIFACTS == true ]]; then
    recipient=$(jq -er '.inputs.image_recipient | select(test("^age1[a-z0-9]{58}$"))' "$GITHUB_EVENT_PATH")
    age -r "$recipient" </dev/null >/dev/null
fi
diag=$dev/diagnostic
bundle=$work/diagnostic
mkdir "$bundle"
fetch_config
checkout https://github.com/msm8916-mainline/lk2nd.git "$lk_rev" "$work/lk"
cd "$work/lk"
git apply "$dev/boot/0001-huawei-y560-lk2nd.patch" "$diag/ram-only.patch"
cp "$diag/y560-guard.h" app/aboot/

arm-linux-gnueabihf-gcc -marm -march=armv7-a -mfpu=vfpv3-d16 -Os -Wall -Wextra -Werror \
    -ffreestanding -fno-stack-protector -fomit-frame-pointer -nostdlib -static -no-pie \
    -Wl,--build-id=none,-e,_start,-s "$diag/init.c" -o "$bundle/init"
arm-linux-gnueabihf-readelf -h -l "$bundle/init"

git init -q "$work/linux"
cd "$work/linux"
git fetch --depth=1 --no-tags https://github.com/msm8916-mainline/linux.git "$linux_rev"
git checkout -q --detach "$linux_rev"
[[ $(git rev-parse HEAD) == "$linux_rev" ]]
cp "$diag/ram.dts" "arch/arm/boot/dts/qcom/${dtb%.dtb}.dts"
(
    export ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- LLVM=1
    # Prevent old modules from becoming built-ins when disabling MODULES.
    sed -E 's/^(CONFIG_[A-Za-z0-9_]+)=m$/# \1 is not set/' "$work/base.config" > "$work/nomods"
    scripts/kconfig/merge_config.sh -m "$work/nomods" "$diag/ram.config"
    make olddefconfig
    cp .config "$bundle/kernel.config"
    python3 "$ci/diagnostic.py" config "$bundle" "$diag"
    make -s -j"$(nproc)" "qcom/$dtb"
    cp "arch/arm/boot/dts/qcom/$dtb" "$bundle/ram.dtb"
    python3 "$ci/diagnostic.py" tree "$bundle" "$diag"
    make -s -j"$(nproc)" zImage
    cmp .config "$bundle/kernel.config"
    cp arch/arm/boot/zImage "$bundle/"
    python3 "$ci/diagnostic.py" pack "$bundle" "$diag"
)

cd "$work/lk"
cp "$bundle/y560-payload.h" app/aboot/
make -s -j"$(nproc)" TOOLCHAIN_PREFIX=arm-none-eabi- LK2ND_FORCE_FASTBOOT=1 \
    LK2ND_DISPLAY=cont-splash lk2nd-msm8909
cp build-lk2nd-msm8909/lk2nd.img "$bundle/lk2nd-ram.img"
python3 "$ci/verify-boot.py" "$bundle/lk2nd-ram.img"
python3 "$ci/diagnostic.py" verify "$bundle" "$diag"
(cd "$bundle" && sha256sum -- *) > "$out/diagnostic.sha256"
if [[ $SAVE_ARTIFACTS == true ]]; then
    tar -C "$bundle" -cf - . | age -r "$recipient" -o "$work/diagnostic.tar.age"
    [[ $(stat -c %s "$work/diagnostic.tar.age") -le $((32*1024*1024)) ]]
    mv "$work/diagnostic.tar.age" "$out/"
fi

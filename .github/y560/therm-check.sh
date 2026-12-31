#!/usr/bin/env bash
# AI-assisted, isolated component check. No kernel image or boot artifacts.
[[ ${GITHUB_ACTIONS:-} == true && $TARGET == therm-check && $ALLOW_SETUP == true ]] || exit 1
(
    cd "$work"
    probe=$dev/power
    flags=(-std=c11 -O2 -Wall -Wextra -Werror)
    gcc "${flags[@]}" -fsanitize=undefined -fno-sanitize-recover=all "$probe/test-therm.c" -o test-therm
    ./test-therm
    arm-linux-gnueabihf-gcc "${flags[@]}" -static "$probe/therm-read.c" -o therm-read
    arm-linux-gnueabihf-readelf -h therm-read | grep -E 'Class:|Machine:'

    git init -q linux
    cd linux
    git fetch --depth=1 --no-tags https://github.com/msm8916-mainline/linux.git "$linux_rev"
    git checkout -q --detach "$linux_rev"
    [[ $(git rev-parse HEAD) == "$linux_rev" ]]
    git apply --whitespace=error "$probe/vadc-errors.patch"
    python3 "$ci/therm-check.py" driver drivers/iio/adc/qcom-spmi-vadc.c > "$work/mock.c"
    gcc "${flags[@]}" -fsanitize=undefined -fno-sanitize-recover=all "$work/mock.c" -o "$work/mock"
    "$work/mock"
    board=arch/arm/boot/dts/qcom/${dtb%.dtb}.dts
    cat "$dev/diagnostic/ram.dts" "$probe/vadc-test.dtsi" > "$board"
    export ARCH=arm CROSS_COMPILE=arm-linux-gnueabihf- LLVM=1
    make -s multi_v7_defconfig
    scripts/config -e ARCH_QCOM -e SPMI -e IIO -e QCOM_SPMI_VADC
    make -s olddefconfig
    grep -Fxq 'CONFIG_QCOM_SPMI_VADC=y' .config
    make -s -j"$(nproc)" "qcom/$dtb"
    make -s -j"$(nproc)" drivers/iio/adc/qcom-spmi-vadc.o
    test -s drivers/iio/adc/qcom-spmi-vadc.o
    python3 "$ci/therm-check.py" tree "${board%.dts}.dtb"
    echo "ARM object and isolated test tree checked. No boot image. Hardware untested."
)

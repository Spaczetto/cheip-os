#!/usr/bin/env bash
# Sourced by build.sh. No Linux build or SD patch for this target.
[[ ${GITHUB_ACTIONS:-} == true && $TARGET == power && $ALLOW_SETUP == true ]] || exit 1
if [[ $SAVE_ARTIFACTS == true ]]; then
    recipient=$(jq -er '.inputs.image_recipient | select(test("^age1[a-z0-9]{58}$"))' "$GITHUB_EVENT_PATH")
    age -r "$recipient" </dev/null >/dev/null
fi
probe=$dev/power
bundle=$work/power
mkdir "$bundle"
gcc -std=c11 -O2 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all \
    "$probe/test.c" -o "$work/test"
"$work/test"
checkout https://github.com/msm8916-mainline/lk2nd.git "$lk_rev" "$work/lk"
cd "$work/lk" || exit 1
git apply "$dev/boot/0001-huawei-y560-lk2nd.patch" "$probe/probe.patch"
cp "$probe"/{observer.h,y560.c} app/aboot/
make -s -j"$(nproc)" TOOLCHAIN_PREFIX=arm-none-eabi- LK2ND_DISPLAY=cont-splash lk2nd-msm8909
build="build-lk2nd-msm8909"
cp "$build/lk2nd.img" "$bundle/lk2nd-power.img"
arm-none-eabi-nm --defined-only "$build/lk" > "$bundle/symbols.txt"
arm-none-eabi-objdump -d "$build/lk" > "$bundle/arm.txt"
python3 "$ci/verify-boot.py" "$bundle/lk2nd-power.img"
python3 "$ci/power.py" "$bundle"
(cd "$bundle" && sha256sum -- *) > "$out/power.sha256"
if [[ $SAVE_ARTIFACTS == true ]]; then
    tar -C "$bundle" -cf - . | age -r "$recipient" -o "$work/power.tar.age"
    [[ $(stat -c %s "$work/power.tar.age") -le $((8*1024*1024)) ]]
    mv "$work/power.tar.age" "$out/"
fi

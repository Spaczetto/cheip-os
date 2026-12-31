#!/usr/bin/env bash
# AI-assisted. Sourced only by the manual image and sd-loader jobs.
[[ ${GITHUB_ACTIONS:-} == true && $ALLOW_SETUP == true && ($TARGET == image || $TARGET == sd-loader) ]] || exit 1
if [[ $TARGET == sd-loader ]]; then
    jq -er '.inputs.sd_pair' "$GITHUB_EVENT_PATH" | python3 "$ci/sd_pair.py" prepare "$work"
    if [[ $SAVE_ARTIFACTS == true ]]; then
        recipient=$(jq -er '.inputs.image_recipient | select(test("^age1[a-z0-9]{58}$"))' "$GITHUB_EVENT_PATH")
        age -r "$recipient" </dev/null >/dev/null
    fi
fi
checkout https://github.com/msm8916-mainline/lk2nd.git "$lk_rev" "$work/lk"
(
    cd "$work/lk"
    git apply "$dev/boot/0001-huawei-y560-lk2nd.patch" "$dev/sd/sd-only.patch"
    if [[ $TARGET == sd-loader ]] && jq -e 'has("trial")' "$work/sd-pair.json" >/dev/null; then
        jq -e '.trial == "touch-v1"' "$work/sd-pair.json" >/dev/null
        git apply "$dev/sd/touch-only.patch"
        cp "$dev/sd/y560-touch.h" lk2nd/boot/
        echo "Y560: experimental RAM-only touch fixup"
    fi
    cp "$work/y560-sd.h" "$dev/diagnostic/y560-guard.h" app/aboot/
    cp "$dev/sd/y560-power.c" "$dev/power/observer.h" app/aboot/
    make -s -j"$(nproc)" TOOLCHAIN_PREFIX=arm-none-eabi- LK2ND_FORCE_FASTBOOT=1 \
        LK2ND_BOOT_MEM_SIZE=0x02f00000 LK2ND_DISPLAY=cont-splash lk2nd-msm8909
    build=build-lk2nd-msm8909
    cp "$build/lk2nd.img" "$work/lk2nd-y560-sd.img"
    arm-none-eabi-objdump -d "$build/lk" > "$work/arm.txt"
    python3 "$ci/verify-boot.py" "$work/lk2nd-y560-sd.img"
    python3 "$ci/sd_pair.py" verify "$work"
)
if [[ $TARGET == sd-loader && $SAVE_ARTIFACTS == true ]]; then
    bundle=$work/sd-loader
    mkdir "$bundle"
    cp "$work"/{lk2nd-y560-sd.img,sd-pair.json,arm.txt} "$bundle/"
    (cd "$bundle" && sha256sum -- *) > "$out/sd-loader.sha256"
    tar -C "$bundle" -cf - . | age -r "$recipient" -o "$work/sd-loader.tar.age"
    [[ $(stat -c %s "$work/sd-loader.tar.age") -le $((12*1024*1024)) ]]
    mv "$work/sd-loader.tar.age" "$out/"
fi

"""Check the Y560 build inputs without installing tools or compiling anything."""
import argparse
import json
from pathlib import Path
import re
import subprocess


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def check(target):
    device = Path("devices/huawei-y560")
    require(not device.is_symlink(), "Unexpected device directory symlink")
    subprocess.run(["python3", "tools/device_check.py", str(device)], check=True)
    spec = json.loads((device / "device.json").read_text())
    for key, value in {"arch": "armv7", "pmos_device": "qcom-msm8909", "install": "sd",
                       "codename": "huawei-y560"}.items():
        require(spec.get(key) == value, f"Expected {key}={value}")
    for path in device.rglob("*"):
        require(not path.is_symlink(), f"Unexpected symlink: {path}")
        require(path.suffix.lower() not in {
            ".img", ".dtb", ".bin", ".fw", ".mbn", ".zip", ".apk", ".rsa", ".pem", ".key",
        }, f"Do not include private material or binaries: {path}")
    require(Path("lk/cheip-sd.patch").is_file(), "Missing upstream Cheip SD patch")
    for file in ("scripts/cross-shell.sh", "scripts/cross-sysroot.sh", "scripts/pmaports-cheip.sh"):
        subprocess.run(["sh", "-n", file], check=True)
    boot = sorted((device / "boot").glob("[0-9][0-9][0-9][0-9]-*.patch"))
    kernel = sorted((device / "kernel").glob("[0-9][0-9][0-9][0-9]-*.patch"))
    for patch in boot + kernel:
        subprocess.run(["git", "apply", "--stat", str(patch)], check=True)
        for line in patch.read_text().splitlines():
            if line.startswith("+"):
                require(not re.search(r"qcom,btc-disabled|cfg_btc_disabled\s*=\s*(true|1)", line),
                        f"Review battery protection in {patch}")
    ready = {
        "bootloader": any(re.search(r'^\+\s*compatible\s*=\s*"huawei,y560"', p.read_text(), re.M)
                          for p in boot),
        "dtb": any("+++ b/arch/arm/boot/dts/qcom/qcom-msm8909-huawei-y560.dts\n"
                   in p.read_text() for p in kernel),
    }
    config = device / "kernel/config-additions"
    if ready["dtb"]:
        dts = (device / "kernel/qcom-msm8909-huawei-y560.dts").read_text()
        lines = "".join("+" + line for line in dts.splitlines(keepends=True))
        require(kernel[0].read_text().endswith(f"@@ -0,0 +1,{len(dts.splitlines())} @@\n" + lines),
                "Patch and reference DTS differ")
    ready["kernel"] = ready["dtb"] and config.is_file() and bool(config.read_text().strip())
    init = device / "sd/init"
    subprocess.run(["git", "apply", "--stat", device / "sd/sd-only.patch"], check=True)
    subprocess.run(["sh", "-n", init], check=True)
    for placeholder in ("@BOOT_UUID@", "@ROOT_UUID@"):
        require(init.read_text().count(placeholder) == 1, "Missing SD UUID placeholder")
    ready["image"] = ready["kernel"] and ready["bootloader"] and all(
        (device / path).is_file() for path in ("kernel/build/prepare-aports.sh",
        "sd/y560-power.c", "power/observer.h", "diagnostic/y560-guard.h"))
    ready["sd-loader"] = ready["image"] and (device / "sd/y560-touch.h").is_file()
    if target in ("check", "sd-loader"):
        subprocess.run(["git", "apply", "--stat", device / "sd/touch-only.patch"], check=True)
    if target in ("image", "sd-loader"):
        sd = (device / "sd/sd-only.patch").read_text()
        calls = [sd.index(call) for call in ("lk2nd_init();", "target_display_init(device.display_panel);",
                                             "if (y560_display()", "display_fastboot_menu();")]
        require(calls == sorted(calls), "Initialize the inherited display before the SD menu")
    diag = device / "diagnostic"
    ready["diagnostic"] = ready["bootloader"] and all(
        (diag / name).is_file() for name in
        ("ram.dts", "ram.config", "init.c", "ram-only.patch", "y560-guard.h"))
    if ready["diagnostic"]:
        subprocess.run(["git", "apply", "--stat", diag / "ram-only.patch"], check=True)
    power = device / "power"
    ready["therm-check"] = (diag / "ram.dts").is_file() and all(
        (power / name).is_file() for name in ("therm.h", "therm-read.c", "test-therm.c",
                                              "vadc-test.dtsi", "vadc-errors.patch"))
    if target in ("therm-check", "check") and ready["therm-check"]:
        subprocess.run(["git", "apply", "--stat", power / "vadc-errors.patch"], check=True)
        subprocess.run(["bash", "-n", Path(__file__).with_name("therm-check.sh")], check=True)
    ready["power"] = ready["bootloader"] and all(
        (power / name).is_file() for name in ("probe.patch", "observer.h", "y560.c", "test.c"))
    if ready["power"]:
        subprocess.run(["git", "apply", "--stat", power / "probe.patch"], check=True)
        if target == "power":
            sources = [(power / path).read_text() for path in ("y560.c", "observer.h")]
            require("Y560 P15 - ODLACZ USB" in sources[0], "Expected P15 observer")
            require(not re.search(r"\b(?:writel|writeb|writehw|writeq|MPM2_MPM_PS_HOLD|reboot_device)\b",
                                  sources[0]), "Unexpected register write in display code")
            require(sources[1].count("writel(") == 1 and
                    "writel((SPMI_CMD_EXT_REG_READ_LONG" in sources[1] and
                    "PMIC_ARB_OBS_CHNLn_CMD0(chan)" in sources[1] and
                    "MPM2_MPM_PS_HOLD" not in sources[1], "Review observer command")
    print("Source checks only. No hardware functionality has been tested.")
    for name, available in ready.items():
        print(f"{name}: {'inputs present' if available else 'waiting for board files'}")
    if target != "check":
        require(ready[target], f"Missing Y560-L01 files for {target}; refusing a generic build.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["check", "bootloader", "dtb", "kernel", "image", "diagnostic", "power", "sd-loader", "therm-check"])
    check(parser.parse_args().target)

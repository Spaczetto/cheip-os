"""Check the dedicated ARM observer entry point and final image."""
from pathlib import Path
import re
import struct
import sys


def verify(folder):
    image = (folder / "lk2nd-power.img").read_bytes()
    kernel, _, ram, _, second = struct.unpack_from("<5I", image, 8)
    # lk2nd/device/2nd/rules.mk supplies one NUL as the placeholder ramdisk.
    offset = 2048 + ((kernel + 2047) & ~2047)
    if ram != 1 or image[offset:offset+2048] != bytes(2048) or second or len(image) > 512 * 1024:
        raise ValueError("Unexpected payload or size")
    body = image[2048:2048+kernel]
    for token in (b"Y560 P14 - UNPLUG USB", b"STOP - KEEP USB OFF", b"BTC TMP REF"):
        if token not in body:
            raise ValueError(f"Missing screen string {token!r}")
    symbols = {line.split()[-1] for line in (folder / "symbols.txt").read_text().splitlines() if line}
    if not {"y560_probe", "bootstrap2", "kmain"} <= symbols:
        raise ValueError("Missing observer entry")
    forbidden = {"aboot_init", "apps_init", "target_init", "target_sdc_init", "fastboot_init",
                 "boot_linux", "target_fastboot_init", "pm8x41_set_boot_done",
                 "pm8x41_clear_pmic_watchdog", "mmc_write", "partition_read_table", "reboot_device",
                 "pmic_arb_write_cmd", "pmic_arb_read_cmd", "udc_init", "fastboot_register"}
    if forbidden & symbols:
        raise ValueError(f"Review retained paths: {sorted(forbidden & symbols)}")
    code = (folder / "arm.txt").read_text()
    bootstrap = code.split("<bootstrap2>:\n", 1)[1].split("\n\n", 1)[0]
    if not re.search(r"\bblx?\s+[0-9a-f]+ <y560_probe>", bootstrap):
        raise ValueError("Check compiled bootstrap call")
    print("Observer entry, screen strings and excluded symbols verified")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))

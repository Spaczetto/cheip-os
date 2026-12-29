"""Check the dedicated ARM observer entry point and final image."""
from pathlib import Path
import re
import struct
import sys


def verify(folder, legacy=False):
    image = (folder / "lk2nd-power.img").read_bytes()
    kernel, _, ram, _, second = struct.unpack_from("<5I", image, 8)
    # lk2nd/device/2nd/rules.mk supplies one NUL as the placeholder ramdisk.
    offset = 2048 + ((kernel + 2047) & ~2047)
    if ram != 1 or image[offset:offset+2048] != bytes(2048) or second or len(image) > 512 * 1024:
        raise ValueError("Unexpected payload or size")
    body = image[2048:2048+kernel]
    markers = (b"Y560 P14 - UNPLUG USB", b"STOP - KEEP USB OFF") if legacy else (
        b"Y560 P15 - ODLACZ USB", b"STOP: POWROT USB", b"STOP: USB + FAST",
        b"STOP: KONIEC POMIARU", b"STOP: BLAD ODCZYTU", b"PON: WARM BLOCKED",
        b"STOP: ZMIANA REJESTRU", b"OFF ms U:%s F:%s")
    for token in (*markers, b"BTC TMP REF"):
        if token not in body:
            raise ValueError(f"Missing screen string {token!r}")
    if not legacy and any(s in body for s in (b"HARD RESET REQUEST", b"POWER OFF REQUEST", b"Y560 P14")):
        raise ValueError("Unexpected legacy exit path")
    symbols = {parts[2]: int(parts[0], 16)
               for line in (folder / "symbols.txt").read_text().splitlines()
               if len(parts := line.split()) == 3}
    for group in ("apps", "fastboot_init", "lk2nd_init", "lk2nd_device_init", "dt_update"):
        if symbols[f"__{group}_start"] != symbols[f"__{group}_end"]:
            raise ValueError(f"Unexpected registrations: {group}")
    if symbols["__ctor_list"] != symbols["__ctor_end"]:
        raise ValueError("Unexpected constructors")
    pos = symbols["registers"] - symbols["_start"]
    if pos < 0 or struct.unpack_from("<23H", body, pos) != (
            0x104, 0x105, 0x805, 0x1005, 0x1205, 0x1305, 0x1605,
            0x1310, 0x1010, 0x1049, 0x1249, 0x1209, 0x124a, 0x1060, 0x1061,
            0x105b, 0x1065, 0x1642, 0x857, 0x801, 0x85a, 0x85b, 0x88f):
        raise ValueError("Review observer register list")
    symbols = set(symbols)
    if not {"y560_probe", "bootstrap2", "kmain"} <= symbols:
        raise ValueError("Missing observer entry")
    forbidden = {"aboot_init", "apps_init", "target_init", "target_sdc_init", "fastboot_init",
                 "boot_linux", "target_fastboot_init", "pm8x41_set_boot_done",
                 "pm8x41_clear_pmic_watchdog", "mmc_write", "partition_read_table", "reboot_device",
                 "pmic_arb_write_cmd", "pmic_arb_read_cmd", "udc_init", "fastboot_register",
                 "shutdown_device", "pmic_reset_configure", "pm8x41_reg_write"}
    if forbidden & symbols:
        raise ValueError(f"Review retained paths: {sorted(forbidden & symbols)}")
    code = (folder / "arm.txt").read_text()
    bootstrap = code.split("<bootstrap2>:\n", 1)[1].split("\n\n", 1)[0]
    if not re.search(r"\bblx?\s+[0-9a-f]+ <y560_probe>", bootstrap):
        raise ValueError("Check compiled bootstrap call")
    print("Observer entry, screen strings and excluded symbols verified")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2:] == ["--legacy-p14"])

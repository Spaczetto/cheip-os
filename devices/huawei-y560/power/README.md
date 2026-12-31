# Y560-L01 power experiments

## Linux thermistor component check

The fork's manual `therm-check` target builds **no boot image**. It
tests the temperature conversion and reader on synthetic files, exercises
the patched polling path with injected failures, cross-compiles the reader
and Linux VADC object, and checks an isolated device tree. It uses a
multi_v7 test configuration. The regular kernel, SD image, RAM diagnostic
and observer do not include these changes. No charging support is implied.

The CM driver exposes the thermistor as `batt_therm` in the VADC device,
using channel 0x30, calibration relative to GND and VDD, and QRD SKUC scale
12. The reference is [KonstaT's ADC code](https://github.com/KonstaT/android_kernel_huawei_msm8909/blob/77c6e77f178876ab80ee9ae8288ae78a753cf3d3/drivers/hwmon/qpnp-adc-common.c#L364-L431).
`therm.h` preserves its table and integer interpolation in tenths of a
degree Celsius, rejecting out-of-table readings. The PMIC die, charger
and battery sensors are different. A generic power-supply temperature
of 25 °C can be a CM error fallback.

The experimental reader requires the five expected IIO labels on device 0.
It brackets a single thermistor sample with two sets of four reference
measurements, including the independent 625/1250 mV channels. The following
are diagnostic screening choices, **not validated hardware limits**:
GND and VDD within 512 counts of nominal, absolute references within
25 mV of nominal on the relative scale, maximum change of 64 counts per
reference, temperature estimates within 0.5 °C and total sampling time
at most 500 ms. A blocked kernel call can exceed that time; rejection
happens only after the call returns. A plausible value cannot rule out
a stuck sensor, wrong bias, missing battery or incorrect calibration.

`vadc-errors.patch` is specific to the isolated polling experiment.
It preserves unclamped codes for the diagnostic, rejects reversed
references and propagates completion and disable errors. VADC probe and
conversion program PMIC registers even when sysfs is only read. Do not
deploy this test DTS or patch on the working preview. Thermistor bias,
physical accuracy, protection during a hang, charger limits and recovery
remain unverified. No charge or shutdown policy uses the estimate.

AI-assisted changes; GPL-2.0-only for the Linux-side code. See `therm.h`
for the table attribution.

## PM8909 observer (P15)

Experimental, AI-assisted, observed once in RAM. Never flash this image.
Only for a physically identified Y560-L01. The board and panel checks
cannot distinguish all devices. This is a separate build of
[lk2nd](https://github.com/msm8916-mainline/lk2nd/tree/de1b35f4bf19b2ea47339fa30e2fd54ca4d0cfca).
Upstream licensing and credits, including the Android fbcon font, apply.

The patched LK bootstrap calls `y560_probe` directly after platform init.
It skips the normal target and application initialization, including MMC,
the Fastboot loop, BOOT_DONE write and Linux handoff. The first bootloader
still uses USB for transfer. Early LK code initializes clocks, interrupts,
RAM mappings and timers. The observer draws on the inherited video buffer
and submits fixed read requests to the SoC SPMI observer. It never programs
the charger or PMIC reset registers. The fork checks excluded symbols in
the linked ELF. Such checks and simulated tests cannot prove hardware safety.

The operator must be able to disconnect USB immediately after transfer,
recover independently of the display and software, and supervise the
entire experiment. The inherited charging state is unknown, even during
transfer. No temperature monitoring is provided. Disconnecting USB data
alone does not remove power. P15 cannot switch off or reboot the handset.
Plan independent physical recovery before any test.

## Screen

`FB` shows address (hex), byte pitch and bits per pixel (decimal). A is
the initial reading. B updates after each sample, with elapsed LK time
in milliseconds. Each row contains raw hexadecimal bytes, in order, from
PMIC slave 0:

| Screen | Addresses | Meaning |
|---|---|---|
| USB CHG CTL | 1310 1010 1049 | USB and charger real-time status, charge control |
| BTC TMP REF | 1249 1209 124a | Battery comparator, temperature status, thermistor reference |
| TIM MAX EOC | 1060 1061 105b | Charge timer enable and limit, termination control |
| CWD BDN PWD | 1065 1642 0857 | Charger watchdog, boot done, PON watchdog enable register |
| REV PS EN RB | 0801 085a 085b 088f | PON revision, PS_HOLD type and enable, reboot reason |

`ERROR` gives the register and failure category: version, missing or
duplicate mapping, observer configuration, bus status, timeout or wrong
identity. `ffff` indicates an unsupported arbiter version. Data are
discarded for that sample.
`TMP` is not degrees Celsius. No byte proves that the cell is safe, that
charging current is zero or that a watchdog will recover a hang.

## Observation and stop conditions

Disconnect USB as soon as the transfer finishes. The 10-second window
allows time for the status bits to clear. It is not a request to wait
before unplugging. `USB`, `FAST` and `BTC` show input-valid, fast-charge
and battery comparator enable bits. `OFF ms U:… F:…` records when each
of the first two bits was first observed clear. A dash means not observed.
These are sample times, not precise physical cable events.

The loop sleeps 500 ms between samples. If both bits clear within the
window, the observer records a baseline and watches for 8 more seconds.
The first later register difference is retained even if it reverses.
`PON` describes reset configuration only. Warm reset remains blocked.
This build never drops PS_HOLD, including in hard-reset or shutdown mode.

| Screen text (Polish, ASCII) | Meaning |
|---|---|
| `ODLACZ KABEL TERAZ` / `NIE PODLACZAJ USB` | Disconnect now / do not reconnect |
| `OBSERWACJA PO USB` | Both bits sampled clear, observation in progress |
| `PROBKI` / `ZMIANA` | Valid sample count / first changed register after both bits cleared |
| `STOP: USB + FAST`, `USB AKTYWNE`, `FAST AKTYWNE` | Indicated flag(s) still asserted at timeout |
| `STOP: PO LIMICIE` | First observation with both flags clear arrived too late |
| `STOP: POWROT USB` / `POWROT FAST` | A previously cleared flag returned |
| `STOP: BLAD ODCZYTU` | Read or identity failure; see `ERROR` |
| `STOP: PRZERWA POMIARU` / `LIMIT PROBEK` | Clock stalled or sample gap above 1 s / 40-sample cap |
| `STOP: ZMIANA REJESTRU` / `KONIEC POMIARU` | Observation completed with / without a detected register change |

`STOP` freezes the result and returns to LK idle. It is never a Linux
boot approval. Clocks, scheduling or hardware access can stall; an
unsupported board or framebuffer can leave the old screen unchanged.
Never assume a hard deadline, long-press reset or automatic return to
the installed OS. The installed OS and vendor firmware may write storage
on restart.

## Single handset observation

The table summarizes all 24 displayed samples, spaced 500 ms apart in LK
time. Times start at the observer, with no timestamp for physical unplug.

| Elapsed ms | USB CHG CTL (hex) | USB / FAST | Result |
|---|---|---|---|
| 0–3000 | `03 20 90` | 1 / 1 | Waiting for both flags to clear |
| 3500 | `05 00 90` | 0 / 0 | First clear sample, comparison baseline |
| 4000–11500 | `04 00 90` | 0 / 0 | `ZMIANA: 1310` first shown at 4000 ms |

`0x1310` is the USB path real-time interrupt status byte. The change
from `05` to `04` cleared bit 0. USB input-valid (bit 1) stayed clear,
as did fast charge (`0x1010`, bit 5). The exact function of bit 0 is
unconfirmed. The 16 identical final samples span 7.5 s. The full 8 s
window includes the initial `05` reading, hence `STOP: ZMIANA REJESTRU`.
Later frames of the frozen screen add no samples.

The charge control byte stayed `90`, the battery comparator enable bit
stayed clear and `PON: WARM BLOCKED` described the inherited reset
configuration. No reset was attempted by P15. Actual current, cell
temperature, independent protection and recovery from a hang remain
unverified. This result does not qualify the separate Linux loader.

## References

Register references: KonstaT `android_kernel_huawei_msm8909` at
`77c6e77f178876ab80ee9ae8288ae78a753cf3d3`, `drivers/power/qpnp-linear-charger.c`;
Linux `1728ab7f6075ea66a7ad1400791c826b9f01f8c3`, `drivers/spmi/spmi-pmic-arb.c`,
`drivers/mfd/qcom-spmi-pmic.c`, `drivers/input/misc/pm8941-pwrkey.c`,
`drivers/power/reset/qcom-pon.c` and `drivers/watchdog/pm8916_wdt.c`.
The 128 observer windows follow the MSM8909 4 MiB mapping and EE 0.
No arbitrary address input, ADC conversion, watchdog test or thermal
protection override is provided.

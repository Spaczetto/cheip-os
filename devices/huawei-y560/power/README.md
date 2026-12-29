# Y560-L01 PM8909 observer (P14)

Experimental, AI-assisted, untested on hardware. Never flash this image.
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
alone does not remove power. No automatic exit is guaranteed.

## Screen

`FB` shows address (hex), byte pitch and bits per pixel (decimal). A and B
are samples on entry and about three seconds later. Each row contains raw
hexadecimal bytes, in order, from PMIC slave 0:

| Screen | Addresses | Meaning |
|---|---|---|
| USB CHG CTL | 1310 1010 1049 | USB and charger real-time status, charge control |
| BTC TMP REF | 1249 1209 124a | Battery comparator, temperature status, thermistor reference |
| TIM MAX EOC | 1060 1061 105b | Charge timer enable and limit, termination control |
| CWD BDN PWD | 1065 1642 0857 | Charger watchdog, boot done, PON watchdog enable register |
| REV PS EN RB | 0801 085a 085b 088f | PON revision, PS_HOLD type and enable, reboot reason |

`ERROR AT` identifies a failed read or identity check; `ffff` indicates
an unsupported arbiter version. Data are discarded for that sample.
`TMP` is not degrees Celsius. No byte proves that the cell is safe, that
charging current is zero or that a watchdog will recover a hang.

The observer stops on failure, invalid USB disconnect or fast charge in
sample B. Otherwise it waits eight more seconds for a photo, then requires
a matching final sample, clear reboot reason bits, a nonzero PON revision,
and an enabled hard reset (7) or shutdown (4) before dropping **SoC**
PS_HOLD. This is a single request; the actual result depends on firmware.
On `STOP` the program returns to LK idle without a further request. An
unsupported board or framebuffer can leave the old screen unchanged.
An independent recovery plan is mandatory. Never assume a time limit,
long-press reset, or return to the installed OS. The installed OS and
vendor firmware may write storage on restart.

Register references: KonstaT `android_kernel_huawei_msm8909` at
`77c6e77f178876ab80ee9ae8288ae78a753cf3d3`, `drivers/power/qpnp-linear-charger.c`;
Linux `1728ab7f6075ea66a7ad1400791c826b9f01f8c3`, `drivers/spmi/spmi-pmic-arb.c`,
`drivers/mfd/qcom-spmi-pmic.c`, `drivers/input/misc/pm8941-pwrkey.c`,
`drivers/power/reset/qcom-pon.c` and `drivers/watchdog/pm8916_wdt.c`.
The 128 observer windows follow the MSM8909 4 MiB mapping and EE 0.
No arbitrary address input, ADC conversion, watchdog test or thermal
protection override is provided.

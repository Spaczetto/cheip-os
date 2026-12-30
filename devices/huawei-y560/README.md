# Huawei Y5 (Y560-L01)

Experimental ARMv7 port for the Snapdragon 210 (MSM8909), 1 GB RAM.
No boot or peripheral has been verified under Cheip OS yet. The `missing`
list in `device.json` currently means untested. Other Y560 variants are
outside the scope of this port.

## Install

There is no installation procedure or verified recovery path yet. Do not
flash an image for another MSM8909 device. The first target is a temporary
boot over USB, followed by a system on microSD with the vendor bootloader
and internal storage preserved.

## Graphical SD preview (experimental)

The fork's `image` job pairs its SD filesystem image with a temporary
Y560-specific lk2nd. The first pair built successfully. In one RAM trial
the phone stayed at the vendor logo. The loader from run `52605429243`
skips the display setup required by the menu. Retire that loader. The
`sd-loader` job can rebuild just the temporary loader for an existing
verified image. The separate `bootloader` job produces a different
Fastboot build. Never flash the preview loader.

The revised SD patch sets up the inherited display after lk2nd initialization
and checks it before entering the local menu. The screen shows the last
stage reached if the attempt stops. `LINUX` indicates the loader is about
to hand over control; it does not confirm kernel execution. Only the
first MBR partition of slot 2 is eligible (`mmc2p0` in LK). The loader
checks the configuration bytes and SHA-256 digests of the kernel, DTB and
initramfs against that build. This does not authenticate the root filesystem.
Normal target initialization can still access internal storage. There is
no second USB command loop or Android fallback on the selected menu path.

`sd/init` requires an SD card, kernel read-only block policy and matching
boot and root filesystem UUIDs. The ext4 lower layer uses `ro,noload`; the
upper layer is a temporary 128 MiB tmpfs. The boot partition stays unmounted
in Linux. Session changes are discarded on power loss or restart. The
intended UI is the packaged Cheip shell through simpledrm and Slint software
rendering at 480×854. Touch, USB data, VM-BMS and PWM backlight control
are disabled. A visible desktop would still need input and power work.

The SD observer checks for stable disconnected readings before loading the
files and compares one more sample before handoff. It cannot detect all
changes between reads, monitor reconnection after handoff or protect the
cell. Neither warm reset nor independent recovery has been validated.
Hardware use remains on hold. This preview was prepared with AI assistance.

## Hardware references

The reference handset running [KonstaKANG CM12.1](https://konstakang.com/devices/y560/CM12.1/)
reports a 480×854 HX8379C TXD panel and FT5x36 touch controller at I²C
address 0x38. Input event numbers can change across kernels. The QRD SKUC
board identifiers and panel name overlap with Acer T01 in lk2nd; neither
is a unique identifier for this handset.

The experimental lk2nd patch replaces the shared SKUC entry in a dedicated
Y560-L01 build. It checks the panel name and assumes the operator has already
identified the model. Never distribute it as a generic MSM8909 image.
The first RAM test used an older image missing this profile: the menu appeared
but volume navigation failed. A second RAM test confirmed both navigation
keys on GPIO 90/91 with the dedicated profile. This tested lk2nd only.

## Standalone power observer (one P15 RAM trial)

The manual `power` target produces a [screen-only observer](power/README.md)
for reviewing inherited PM8909 settings. The previous P14 observer showed
two sets of readings and stopped with USB valid and fast charge asserted
on the test handset. In one P15 trial both flags first read clear at
3.5 s and stayed clear in the samples through 11.5 s. Another USB status
bit changed at 4 s, resulting in `STOP: ZMIANA REJESTRU`. Battery
protection and automatic recovery remain unverified. P15 leaves the
final result on screen and cannot load Linux. A missing
or unresponsive screen can require independent physical recovery. Keep the
image offline until the risks and recovery procedure have been reviewed.

## Separate RAM diagnostic (untested)

`diagnostic/` is a standalone experiment for the fork's manual `diagnostic`
job. It pairs a restricted lk2nd with one SHA-256-pinned Android v0 payload
(ARM zImage, one appended DTB and a tiny newc initramfs). Use neither image
for installation. The regular SD build does not use this path.

The loader uses the original lk2nd Fastboot layout, with no extlinux search
or Continue menu. It checks the detected panel and splash buffer before
loading Linux and verifies the generated simplefb reservation before handoff.
`y560:display` reports the accepted address, dimensions, pixel stride and
depth or `blocked`. The original firmware and lk2nd can still access storage.
Only Linux is built without block devices, MMC, networking, USB or modules.

PID 1 uses the console and read-only sysfs. It requests a normal restart
after 15 one-second samples or earlier on missing display or CPU temperature
data, or a CPU reading outside (0, 60°C). This is an extra precaution.
It cannot enforce a deadline if startup or restart hangs. The existing OS
can write to storage after restart. The diagnostic has no battery thermistor
monitor and cannot establish the firmware's charger limits or timer state.
Keep both images offline pending independent review and hardware approval.
Source changes and CI checks were prepared with AI assistance.

The experimental Linux tree disables the internal eMMC controller, WCNSS
and the unverified touch binding. This does not restrict vendor bootloader
or fastboot access. Charger settings, battery data, regulators and the
framebuffer layout still require board-level review before any Linux boot.

The pinned `pm8916_lbc` driver clears the hardware charge timeout at probe.
This tree leaves that driver unbound and uses `pm8909_usbin` for USB cable
detection. It cannot establish the state left by earlier firmware. Do not rely
on charging, the reported charge state or the battery percentage. Builds
through `2dc04da` still enable the LBC driver and must not be booted.

The [archived Nura port](https://gitlab.nura.eco/nura/pmaports/-/tree/ab4399185192676919fafa55a2e2a30a4833ddf9/device/archived/device-huawei-y560)
uses a vendor 3.10 kernel. The intended base is the [generic MSM8909 port](https://gitlab.nura.eco/nura/pmaports/-/tree/ab4399185192676919fafa55a2e2a30a4833ddf9/device/testing/device-qcom-msm8909)
with a dedicated board description. Use the [L01 sources](https://github.com/KonstaT/android_kernel_huawei_msm8909/blob/77c6e77f178876ab80ee9ae8288ae78a753cf3d3/arch/arm/boot/dts/qcom/yep-msm8909-y560-l01-base.dtsi)
for reference. Preserve hardware thermal and charging protection; the
vendor `qcom,btc-disabled` setting must not be carried over.

Device research and these initial notes were prepared with AI assistance.

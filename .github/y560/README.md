# Y560-L01 fork builds

This folder and `y560-build.yml` live on the fork's `main` branch only.
The workflow reads the current tip of `port/huawei-y560` at checkout.
Both commit IDs are recorded in each run. Re-dispatch after a fix; a
re-run also resolves the port branch again. There are no push or scheduled
triggers in this workflow. It never publishes releases or connects to a phone.
The fork's `main` preserves upstream workflows in `.github/upstream-workflows/`
outside the active directory. Recheck triggers before syncing from upstream.

Use **Actions → Huawei Y560-L01 → Run workflow**, with branch **main**.
The default `check` validates metadata and lists missing inputs without
installing software. Each other target requires explicit runner setup approval.
Only the selected component runs on standard hosted Ubuntu runners on this
public fork. Check the account's storage allowance before opting in to
artifacts. Uploaded logs expire after three days, binaries after one day.
`check` uses only the regular Actions log, with no artifact upload.

| Target | Inputs under `devices/huawei-y560/` | Output |
|---|---|---|
| `check` | `device.json` | Validation log |
| `bootloader` | `boot/NNNN-*.patch` adding `huawei,y560` after `lk/cheip-sd.patch` | lk2nd in forced fastboot mode |
| `dtb` | `kernel/NNNN-*.patch` adding `qcom-msm8909-huawei-y560.dts` and Makefile entry | DTB |
| `kernel` | Same series plus `kernel/config-additions` for the Nura ARMv7 config | zImage, DTB, config, modules |
| `image` | Kernel, package hook, SD init, display and power guards, SD-only lk2nd patch | Paired encrypted SD image and temporary loader when saving artifacts |

The AI-assisted `image` job builds the Nura kernel with built-in OverlayFS,
packages the ARMv7 Cheip shell and derives a small newc from selected files
of the installed initramfs. The preview has no default SSH service or
Waydroid. Its startup script uses the two filesystem UUIDs and directs
session writes to RAM. `check-image.py` estimates memory usage and generates
the pins for the dedicated SD loader after reading the boot files back.
The loader uses a 47 MiB boot window. It does not use `lk/cheip-sd.patch`.
The encrypted pair shares the 420 MiB output cap. Public metadata still
includes checksums. Pinned revisions do not freeze Alpine edge mirrors.
No official signing key is needed. Hardware use remains on hold.

Passing checks does not prove a successful boot. Review the board selection,
reserved memory, SD geometry, power protections and recovery plan on real
hardware separately. Do not flash these artifacts.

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
| `image` (locked) | Kernel inputs plus `build/prepare-aports.sh` | SD image digest and checked DTB only |

The future device hook takes the pmaports and Cheip OS paths. It must
register the patches, merge the config, bump the kernel and device package
revisions, and arrange a single explicit Huawei FDT in extlinux. The draft
uses the local Nura kernel build, no default SSH service, no Waydroid and
a disposable login password. No official signing key is needed.
`check.py` blocks this job before runner setup until package licensing,
the upstream sysroot script's `--allow-untrusted` setup, first-boot storage
writes and charging safety have been reviewed. The filesystem image stays
on the disposable runner. Pinned Git revisions do not freeze Alpine edge
package mirrors.

Passing checks does not prove a successful boot. Review the board selection,
reserved memory, SD geometry, power protections and recovery plan on real
hardware separately. Do not flash these artifacts.

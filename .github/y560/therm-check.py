"""AI-assisted isolated tests; use the patched conversion function verbatim."""
from pathlib import Path
import subprocess
import sys


def mock(source):
    start = source.index("static int vadc_do_conversion(")
    end = source.index("\n}", start) + 2
    print(r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
typedef unsigned short u16;
struct vadc_priv { int poll_eoc; };
struct vadc_channel_prop { unsigned avg_samples; };
#define BIT(n) (1U << (n))
#define VADC_CONV_TIME_MIN_US 2000U
#define mutex_lock(x) ((void)0)
#define mutex_unlock(x) ((void)0)
#define reinit_completion(x) ((void)0)
#define wait_for_completion_timeout(x, n) (1)
#define dev_err(d, ...) ((void)0)
#define vadc_configure(d, p) (0)
#define vadc_write(d, reg, val) (0)
#define vadc_poll_wait_eoc(d, n) ((void)(n), poll_error)
#define vadc_set_state(d, on) ((on) ? 0 : (++disabled, disable_error))
#define vadc_read_result(d, out) (++reads, *(out) = 33792, 0)
static int poll_error, disable_error, reads, disabled;
""")
    print(source[start:end])
    print(r"""
int main(void)
{
    struct vadc_priv v = {1};
    struct vadc_channel_prop p = {0};
    u16 result = 0;
    poll_error = -ETIMEDOUT;
    assert(vadc_do_conversion(&v, &p, &result) == -ETIMEDOUT);
    assert(!reads && !result && disabled == 1);
    poll_error = -EIO;
    disable_error = -EBUSY;
    assert(vadc_do_conversion(&v, &p, &result) == -EIO);
    assert(!reads && !result && disabled == 2);
    poll_error = 0;
    assert(vadc_do_conversion(&v, &p, &result) == -EBUSY);
    assert(reads == 1 && disabled == 3);
    disable_error = 0;
    assert(!vadc_do_conversion(&v, &p, &result));
    assert(reads == 2 && result == 33792 && disabled == 4);
    puts("Polling timeout, bus error, disable error and success paths passed");
}
""")


def tree(path):
    def get(*args):
        return subprocess.check_output(["fdtget", *args], text=True).strip()

    def expect(node, key, value, kind="s"):
        if get("-t", kind, path, node, key) != value:
            raise SystemExit(f"Unexpected {node}: {key}")

    pmic = "/soc@0/spmi@200f000/pmic@0"
    adc = pmic + "/adc@3100"
    expect("/", "compatible", "huawei,y560 qcom,msm8909")
    for node in [pmic + "/charger@1000", pmic + "/vm-bms@4000", "/soc@0/sdhci@7824000",
                 "/soc@0/sdhci@7864000", "/soc@0/usb@78d9000"]:
        expect(node, "status", "disabled")
    expect(adc, "compatible", "qcom,spmi-vadc")
    expect(adc, "reg", "3100", "x")
    if "interrupts" in get("-p", path, adc).split():
        raise SystemExit("Expected polling")
    channels = {9: "ref625", 10: "ref1250", 14: "gnd", 15: "vdd", 48: "batt-therm"}
    if set(get("-l", path, adc).split()) != {f"channel@{n:x}" for n in channels}:
        raise SystemExit("Unexpected VADC channels")
    for n, label in channels.items():
        node = f"{adc}/channel@{n:x}"
        expect(node, "reg", str(n), "u")
        expect(node, "label", "y560-" + label)
        expect(node, "qcom,decimation", "512" if n == 48 else "1024", "u")
        if ("qcom,ratiometric" in get("-p", path, node).split()) != (n == 48):
            raise SystemExit("Unexpected calibration")
    expect(adc + "/channel@30", "qcom,hw-settle-time", "200", "u")


if __name__ == "__main__":
    mode, arg = sys.argv[1:]
    if mode == "driver":
        mock(Path(arg).read_text())
    elif mode == "tree":
        tree(arg)
    else:
        raise SystemExit("Expected driver or tree")

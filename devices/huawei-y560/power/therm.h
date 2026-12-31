/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * SKUC table: Copyright (c) 2012-2014, The Linux Foundation.
 * Temperature table modifications credited to xiongzuan, 2015-04-02.
 * KonstaT/android_kernel_huawei_msm8909, 77c6e77f178876ab80ee9ae8288ae78a753cf3d3
 * drivers/hwmon/qpnp-adc-common.c, adcmap_qrd_skuc_btm_threshold.
 * AI-assisted diagnostic only. This cannot authorize charging.
 */
#ifndef Y560_THERM_H
#define Y560_THERM_H

/* Millivolts at -40, -38, ... +88 degrees Celsius. */
static const int skuc_mv[] = {
	1709, 1700, 1689, 1677, 1665, 1652, 1637, 1622, 1585, 1570,
	1549, 1535, 1515, 1495, 1468, 1445, 1425, 1384, 1349, 1327,
	1300, 1270, 1245, 1213, 1190, 1156, 1123, 1088, 1054, 1020,
	985, 951, 917, 883, 850, 817, 785, 753, 722, 692,
	663, 634, 606, 580, 554, 529, 505, 481, 459, 438,
	417, 398, 379, 361, 344, 328, 312, 298, 283, 270,
	257, 245, 234, 223, 212
};

struct references {
	int gnd, vdd, low, high;
};

static int skuc_decic(int mv, int *out)
{
	if (mv > skuc_mv[0] || mv < skuc_mv[64])
		return 0;
	for (int i = 0; i < 64; i++) {
		if (mv >= skuc_mv[i+1]) {
			*out = -400 + 20*i + 20*(skuc_mv[i]-mv)/(skuc_mv[i]-skuc_mv[i+1]);
			return 1;
		}
	}
	return 0;
}

static int ratio_mv(struct references r, int code)
{
	return (code - r.gnd) * 1800 / (r.vdd - r.gnd);
}

static int valid_refs(struct references r)
{
	/* Conservative diagnostic filters, not PMIC or cell specifications. */
	if (r.gnd < 0x6000-512 || r.gnd > 0x6000+512 ||
	    r.vdd < 0xa800-512 || r.vdd > 0xa800+512 ||
	    !(r.gnd < r.low && r.low < r.high && r.high < r.vdd))
		return 0;
	int lo = ratio_mv(r, r.low), hi = ratio_mv(r, r.high);
	return lo >= 600 && lo <= 650 && hi >= 1225 && hi <= 1275;
}

static int close_code(int a, int b)
{
	return a - b >= -64 && a - b <= 64;
}

static int therm_sample(struct references a, int raw, struct references b, int *out)
{
	if (!valid_refs(a) || !valid_refs(b) ||
	    !close_code(a.gnd, b.gnd) || !close_code(a.vdd, b.vdd) ||
	    !close_code(a.low, b.low) || !close_code(a.high, b.high) ||
	    raw <= a.gnd || raw >= a.vdd || raw <= b.gnd || raw >= b.vdd)
		return 0;
	int t1, t2;
	if (!skuc_decic(ratio_mv(a, raw), &t1) || !skuc_decic(ratio_mv(b, raw), &t2) ||
	    t1 - t2 < -5 || t1 - t2 > 5)
		return 0;
	*out = (t1 + t2) / 2;
	return 1;
}
#endif

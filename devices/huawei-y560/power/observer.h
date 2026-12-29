/* SPDX-License-Identifier: BSD-3-Clause */
/* PM8909, SPMI arbiter v2/v3, EE 0. No data channel or PMIC writes.
 * Register references and limitations are in README.md. */
enum field {
	TYPE_ID, MODEL_ID, PON_ID, LBC_ID, BAT_ID, USB_ID, MISC_ID,
	USB_RT, CHG_RT, CHG_CTL, BTC, TEMP, THERM_REF, TIMER_EN, TIMER_MAX,
	EOC, CHG_WD, BOOT_DONE, PON_WD, PON_REV, HOLD_TYPE, HOLD_EN, REASON,
	FIELDS
};

static const uint16_t registers[FIELDS] = {
	0x104, 0x105, 0x805, 0x1005, 0x1205, 0x1305, 0x1605,
	0x1310, 0x1010, 0x1049, 0x1249, 0x1209, 0x124a, 0x1060, 0x1061,
	0x105b, 0x1065, 0x1642, 0x857, 0x801, 0x85a, 0x85b, 0x88f
};
static const uint8_t expected[] = {0x51, 0x0d, 1, 0x15, 0x16, 0x17, 0x18};

struct sample {
	uint8_t v[FIELDS];
	uint16_t failed;
	const char *error;
};

static const char *observe(enum field field, uint8_t *out)
{
	unsigned i, chan = 128;
	uint32_t status, addr = registers[field];
	/* Only the 128 mapped 32 KiB windows. Match all 12 PPID bits. */
	for (i = 0; i < 128; i++) {
		if (((readl(PMIC_ARB_REG_CHLN(i)) >> 8) & 0xfff) != addr >> 8)
			continue;
		if (chan != 128)
			return "DUPLICATE";
		chan = i;
	}
	if (chan == 128)
		return "NO MAP";
	if (readl(PMIC_ARB_OBS_CHNLn_CONFIG(chan)) != 0)
		return "CONFIG";

	/* One-byte extended register read, with a finite polling budget. */
	writel((SPMI_CMD_EXT_REG_READ_LONG << PMIC_ARB_CMD_OPCODE_SHIFT) |
	       ((addr & 255) << PMIC_ARB_CMD_ADDR_OFFSET_SHIFT),
	       PMIC_ARB_OBS_CHNLn_CMD0(chan));
	for (i = 0; i < 20000; i++) {
		status = readl(PMIC_ARB_OBS_CHNLn_STATUS(chan));
		if (!status)
			continue;
		if (status != 1)
			return "BUS";
		*out = readl(PMIC_ARB_OBS_CHNLn_RDATA(chan, 0)) & 255;
		return NULL;
	}
	return "TIMEOUT";
}

static int capture(struct sample *s)
{
	unsigned i;
	uint32_t version = readl(PMIC_ARB_SPMI_HW_VERSION);
	s->failed = 0xffff;
	s->error = "VERSION";
	if (version < 0x20010000 || version >= 0x50000000)
		return 0;
	for (i = 0; i < FIELDS; i++) {
		s->failed = registers[i];
		s->error = observe(i, &s->v[i]);
		if (s->error)
			return 0;
		if (i < sizeof(expected) && s->v[i] != expected[i]) {
			s->error = "IDENTITY";
			return 0;
		}
	}
	s->failed = 0;
	return 1;
}

/* Estimate the P14 reset policy for display only. P15 never drops PS_HOLD. */
static const char *reset_status(const struct sample *s)
{
	const uint8_t *v = s->v;
	if (s->failed)
		return "PON: UNKNOWN";
	if (v[REASON] & 0xfc)
		return "PON: REASON SET";
	if (!v[PON_REV])
		return "PON: REV ZERO";
	if (!(v[HOLD_EN] & 0x80))
		return "PON: DISABLED";
	switch (v[HOLD_TYPE] & 15) {
	case 1: return "PON: WARM BLOCKED";
	case 4: return "PON: OFF (OBSERVE)";
	case 7: return "PON: HARD (OBSERVE)";
	default: return "PON: TYPE BLOCKED";
	}
}

enum { STEP_MS = 500, WAIT_MS = 10000, WATCH_MS = 8000, MAX_SAMPLES = 40 };
struct trace {
	unsigned count, last_ms;
	unsigned usb_clear_ms, fast_clear_ms, both_clear_ms;
	int usb_clear, fast_clear, watching;
	uint16_t changed;
	struct sample reference;
};

/* A null result means continue. Never consume a partial read. Retain the
 * first observed clear times and first change during the quiet window. */
static const char *update_trace(struct trace *t, const struct sample *s, unsigned ms)
{
	unsigned i;
	if (s->failed)
		return "STOP: BLAD ODCZYTU";
	if (t->count && (ms <= t->last_ms || ms - t->last_ms > 1000))
		return "STOP: PRZERWA POMIARU";
	t->last_ms = ms;
	t->count++;
	int usb = !!(s->v[USB_RT] & 2), fast = !!(s->v[CHG_RT] & 32);
	if (usb && t->usb_clear)
		return "STOP: POWROT USB";
	if (fast && t->fast_clear)
		return "STOP: POWROT FAST";
	if (!usb && !t->usb_clear) {
		t->usb_clear = 1;
		t->usb_clear_ms = ms;
	}
	if (!fast && !t->fast_clear) {
		t->fast_clear = 1;
		t->fast_clear_ms = ms;
	}
	if (!t->watching) {
		if (ms > WAIT_MS && !usb && !fast)
			return "STOP: PO LIMICIE";
		if (ms >= WAIT_MS && (usb || fast))
			return usb && fast ? "STOP: USB + FAST" :
			       usb ? "STOP: USB AKTYWNE" : "STOP: FAST AKTYWNE";
		if (!usb && !fast) {
			t->watching = 1;
			t->both_clear_ms = ms;
			t->reference = *s;
		}
	} else {
		for (i = 0; !t->changed && i < FIELDS; i++)
			if (t->reference.v[i] != s->v[i])
				t->changed = registers[i];
		if (ms - t->both_clear_ms >= WATCH_MS)
			return t->changed ? "STOP: ZMIANA REJESTRU" : "STOP: KONIEC POMIARU";
	}
	return t->count >= MAX_SAMPLES ? "STOP: LIMIT PROBEK" : NULL;
}

static int valid_display(uint32_t base, uint32_t size, uint32_t pitch,
			 uint32_t xy, uint32_t config, unsigned bytes)
{
	return size == ((854u << 16) | 480) && !xy && ((config >> 19) & 3) != 1 &&
		bytes >= 2 && bytes <= 4 && pitch >= 480 * bytes && pitch <= 512 * bytes &&
		pitch % bytes == 0 && !(base & 4095) && base >= 0x83000000 &&
		base <= 0x83c00000 - pitch * 854;
}

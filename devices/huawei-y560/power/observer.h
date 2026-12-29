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
};

static int observe(enum field field, uint8_t *out)
{
	unsigned i, chan = 128;
	uint32_t status, addr = registers[field];
	/* Only the 128 mapped 32 KiB windows. Match all 12 PPID bits. */
	for (i = 0; i < 128; i++) {
		if (((readl(PMIC_ARB_REG_CHLN(i)) >> 8) & 0xfff) != addr >> 8)
			continue;
		if (chan != 128)
			return 0;
		chan = i;
	}
	if (chan == 128 || readl(PMIC_ARB_OBS_CHNLn_CONFIG(chan)) != 0)
		return 0;

	/* One-byte extended register read, with a finite polling budget. */
	writel((SPMI_CMD_EXT_REG_READ_LONG << PMIC_ARB_CMD_OPCODE_SHIFT) |
	       ((addr & 255) << PMIC_ARB_CMD_ADDR_OFFSET_SHIFT),
	       PMIC_ARB_OBS_CHNLn_CMD0(chan));
	for (i = 0; i < 20000; i++) {
		status = readl(PMIC_ARB_OBS_CHNLn_STATUS(chan));
		if (!status)
			continue;
		if (status != 1)
			return 0;
		*out = readl(PMIC_ARB_OBS_CHNLn_RDATA(chan, 0)) & 255;
		return 1;
	}
	return 0;
}

static int capture(struct sample *s)
{
	unsigned i;
	uint32_t version = readl(PMIC_ARB_SPMI_HW_VERSION);
	s->failed = 0xffff;
	if (version < 0x20010000 || version >= 0x50000000)
		return 0;
	for (i = 0; i < FIELDS; i++) {
		s->failed = registers[i];
		if (!observe(i, &s->v[i]) || (i < sizeof(expected) && s->v[i] != expected[i]))
			return 0;
	}
	s->failed = 0;
	return 1;
}

/* Honor an already armed shutdown/hard reset only. Never program the
 * reset type, erase a reason, pet a watchdog or infer cell safety. */
static int exit_mode(const struct sample *a, const struct sample *b)
{
	const uint8_t *v = b->v;
	unsigned i, type = v[HOLD_TYPE] & 15;
	if (a->failed || b->failed)
		return 0;
	for (i = 0; i < FIELDS; i++)
		if (a->v[i] != v[i])
			return 0;
	if ((v[USB_RT] & 2) || (v[CHG_RT] & 32) || (v[REASON] & 0xfc) ||
	    !v[PON_REV] || !(v[HOLD_EN] & 0x80))
		return 0;
	return type == 4 || type == 7 ? type : 0;
}

static int valid_display(uint32_t base, uint32_t size, uint32_t pitch,
			 uint32_t xy, uint32_t config, unsigned bytes)
{
	return size == ((854u << 16) | 480) && !xy && ((config >> 19) & 3) != 1 &&
		bytes >= 2 && bytes <= 4 && pitch >= 480 * bytes && pitch <= 512 * bytes &&
		pitch % bytes == 0 && !(base & 4095) && base >= 0x83000000 &&
		base <= 0x83c00000 - pitch * 854;
}

// SPDX-License-Identifier: BSD-3-Clause
/* Host-only synthetic arbiter. Built and run on the temporary CI runner. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define PMIC_ARB_SPMI_HW_VERSION 0
#define PMIC_ARB_REG_CHLN(n) (1 + (n))
#define PMIC_ARB_OBS_CHNLn_CONFIG(n) (256 + (n))
#define PMIC_ARB_OBS_CHNLn_CMD0(n) (512 + (n))
#define PMIC_ARB_OBS_CHNLn_STATUS(n) (768 + (n))
#define PMIC_ARB_OBS_CHNLn_RDATA(n, r) (1024 + (n))
#define SPMI_CMD_EXT_REG_READ_LONG 1
#define PMIC_ARB_CMD_OPCODE_SHIFT 27
#define PMIC_ARB_CMD_ADDR_OFFSET_SHIFT 4
static uint32_t mem[1152], polls, commands, fault, stalled;
static uint8_t values[0x1700];

static uint32_t readl(unsigned addr)
{
	assert(addr < 1152);
	if (addr >= 768 && addr < 896)
		polls++;
	return mem[addr];
}

static void writel(uint32_t command, unsigned addr)
{
	assert(addr >= 512 && addr < 640 && (command & ~0xff0u) == (1u << 27));
	unsigned chan = addr - 512, reg = (chan << 8) | ((command >> 4) & 255);
	assert(reg < sizeof(values));
	mem[768 + chan] = stalled ? 0 : reg == fault ? 3 : 1;
	mem[1024 + chan] = values[reg];
	commands++;
}

#include "observer.h"

static void check_trace(struct sample s)
{
	struct trace t = {0};
	unsigned i;
	const char *result;
	/* Model P14: both bits still asserted at 3 s, warm reset selected. */
	s.v[USB_RT] = 3;
	s.v[CHG_RT] = 0x21;
	s.v[HOLD_TYPE] = 1;
	assert(!strcmp(reset_status(&s), "PON: WARM BLOCKED"));
	for (i = 0; i < 4500; i += STEP_MS)
		assert(!update_trace(&t, &s, i));
	s.v[USB_RT] &= ~2;
	assert(!update_trace(&t, &s, 4500) && !t.watching);
	s.v[CHG_RT] &= ~32;
	for (i = 5000; i < 13000; i += STEP_MS)
		assert(!update_trace(&t, &s, i));
	assert(t.watching && t.usb_clear_ms == 4500 && t.fast_clear_ms == 5000);
	assert(!strcmp(update_trace(&t, &s, 13000), "STOP: KONIEC POMIARU"));
	assert(!t.changed);

	for (i = 1; i < 4; i++) {
		t = (struct trace){0};
		s.v[USB_RT] = (i & 1) ? 2 : 0;
		s.v[CHG_RT] = (i & 2) ? 32 : 0;
		for (unsigned ms = 0; ms < WAIT_MS; ms += STEP_MS)
			assert(!update_trace(&t, &s, ms));
		struct trace late = t;
		result = update_trace(&t, &s, WAIT_MS);
		assert(!strcmp(result, i == 1 ? "STOP: USB AKTYWNE" :
			       i == 2 ? "STOP: FAST AKTYWNE" : "STOP: USB + FAST"));
		s.v[USB_RT] = s.v[CHG_RT] = 0;
		assert(!strcmp(update_trace(&late, &s, WAIT_MS+1), "STOP: PO LIMICIE"));
	}
	t = (struct trace){0};
	assert(!update_trace(&t, &s, 0) && t.watching && t.both_clear_ms == 0);
	struct trace initial = t;
	s.v[USB_RT] = 2;
	assert(!strcmp(update_trace(&t, &s, 500), "STOP: POWROT USB"));
	t = initial;
	s.v[USB_RT] = 0;
	s.v[CHG_RT] = 32;
	assert(!strcmp(update_trace(&t, &s, 500), "STOP: POWROT FAST"));
	s.v[CHG_RT] = 0;
	t = initial;
	assert(!strcmp(update_trace(&t, &s, 1001), "STOP: PRZERWA POMIARU"));
	assert(!strcmp(update_trace(&t, &s, 0), "STOP: PRZERWA POMIARU"));
	t = initial;
	s.v[BTC] ^= 128;
	assert(!update_trace(&t, &s, 500) && t.changed == 0x1249);
	s.v[BTC] ^= 128;
	for (i = 1000; i < WATCH_MS; i += STEP_MS)
		assert(!update_trace(&t, &s, i));
	assert(!strcmp(update_trace(&t, &s, WATCH_MS), "STOP: ZMIANA REJESTRU"));
	t = initial;
	for (i = 1; i < MAX_SAMPLES-1; i++)
		assert(!update_trace(&t, &s, i));
	assert(!strcmp(update_trace(&t, &s, i), "STOP: LIMIT PROBEK"));
	puts("P15 transitions, deadlines, reconnects and P14 replay passed");
}

int main(void)
{
	struct sample a, b;
	unsigned i;
	mem[0] = 0x20010000;
	for (i = 1; i < 128; i++)
		mem[i+1] = i << 8;
	values[0x104] = 0x51;
	values[0x105] = 0x0d;
	values[0x805] = 1;
	values[0x1005] = 0x15;
	values[0x1205] = 0x16;
	values[0x1305] = 0x17;
	values[0x1605] = 0x18;
	values[0x801] = 1;
	values[0x85a] = 7;
	values[0x85b] = 128;
	assert(capture(&a) && capture(&b) && !strcmp(reset_status(&a), "PON: HARD (OBSERVE)"));
	assert(commands == 2 * FIELDS);
	check_trace(a);
	for (i = 0; i < FIELDS; i++) {
		struct trace t = {0};
		assert(!update_trace(&t, &a, 0));
		fault = registers[i];
		assert(!capture(&b) && b.failed == fault && !strcmp(b.error, "BUS"));
		assert(!strcmp(update_trace(&t, &b, 500), "STOP: BLAD ODCZYTU"));
		assert(t.count == 1 && !strcmp(reset_status(&b), "PON: UNKNOWN"));
	}
	fault = 0;
	for (i = 0; i < sizeof(expected); i++) {
		values[registers[i]] ^= 1;
		assert(!capture(&b) && b.failed == registers[i] && !strcmp(b.error, "IDENTITY"));
		values[registers[i]] ^= 1;
	}
	for (i = 0; i < 256; i++) {
		b = a;
		b.v[HOLD_TYPE] = i;
		assert(!strcmp(reset_status(&b), i % 16 == 4 ? "PON: OFF (OBSERVE)" :
			i % 16 == 7 ? "PON: HARD (OBSERVE)" :
			i % 16 == 1 ? "PON: WARM BLOCKED" : "PON: TYPE BLOCKED"));
	}
	b = a; b.v[HOLD_EN] = 0; assert(!strcmp(reset_status(&b), "PON: DISABLED"));
	b = a; b.v[REASON] = 8; assert(!strcmp(reset_status(&b), "PON: REASON SET"));
	b = a; b.v[PON_REV] = 0; assert(!strcmp(reset_status(&b), "PON: REV ZERO"));
	mem[2] = 0x10100; assert(!capture(&b) && !strcmp(b.error, "NO MAP"));
	mem[2] = 0x100; mem[128] = 0x100; assert(!capture(&b) && !strcmp(b.error, "DUPLICATE"));
	mem[128] = 0; mem[257] = 1; assert(!capture(&b) && !strcmp(b.error, "CONFIG"));
	mem[257] = 0; mem[0] = 0x50000000; assert(!capture(&b) && !strcmp(b.error, "VERSION"));
	mem[0] = 0x10000000; assert(!capture(&b));
	mem[0] = 0x30000000; stalled = 1; polls = 0;
	assert(!capture(&b) && polls == 20000 && b.failed == 0x104 && !strcmp(b.error, "TIMEOUT"));
	unsigned size = 854u << 16 | 480;
	for (i = 2; i <= 4; i++) {
		assert(valid_display(0x83000000, size, 480*i, 0, 0, i));
		assert(valid_display(0x83000000, size, 512*i, 0, 0, i));
		assert(!valid_display(0x83000000, size, 480*i+1, 0, 0, i));
		assert(!valid_display(0x83000001, size, 480*i, 0, 0, i));
		assert(!valid_display(0x83bff000, size, 480*i, 0, 0, i));
		assert(!valid_display(0x83000000, size, 480*i, 0, 1 << 19, i));
	}
	puts("Observer synthetic tests passed");
	return 0;
}

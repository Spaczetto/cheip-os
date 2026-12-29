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
	assert(capture(&a) && capture(&b) && exit_mode(&a, &b) == 7);
	assert(commands == 2 * FIELDS);
	for (i = 0; i < FIELDS; i++) {
		b = a;
		b.v[i] ^= 1;
		assert(!exit_mode(&a, &b));
		fault = registers[i];
		assert(!capture(&b) && b.failed == fault && !exit_mode(&a, &b));
	}
	fault = 0;
	for (i = 0; i < sizeof(expected); i++) {
		values[registers[i]] ^= 1;
		assert(!capture(&b) && b.failed == registers[i]);
		values[registers[i]] ^= 1;
	}
	for (i = 0; i < 256; i++) {
		b = a;
		b.v[HOLD_TYPE] = i;
		assert(exit_mode(&b, &b) == ((i % 16 == 4 || i % 16 == 7) ? (int)i % 16 : 0));
	}
	b = a; b.v[HOLD_EN] = 0; assert(!exit_mode(&b, &b));
	b = a; b.v[USB_RT] = 2; assert(!exit_mode(&b, &b));
	b = a; b.v[CHG_RT] = 32; assert(!exit_mode(&b, &b));
	b = a; b.v[REASON] = 8; assert(!exit_mode(&b, &b));
	b = a; b.v[PON_REV] = 0; assert(!exit_mode(&b, &b));
	mem[2] = 0x10100; assert(!capture(&b)); /* Wrong slave */
	mem[2] = 0x100; mem[128] = 0x100; assert(!capture(&b));
	mem[128] = 0; mem[257] = 1; assert(!capture(&b));
	mem[257] = 0; mem[0] = 0x50000000; assert(!capture(&b));
	mem[0] = 0x10000000; assert(!capture(&b));
	mem[0] = 0x30000000; stalled = 1; polls = 0;
	assert(!capture(&b) && polls == 20000 && b.failed == 0x104);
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

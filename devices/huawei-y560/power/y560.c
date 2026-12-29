// SPDX-License-Identifier: BSD-3-Clause
/* Standalone screen-only observer for a physically identified Y560-L01. */
#include <debug.h>
#include <arch/ops.h>
#include <bits.h>
#include <board.h>
#include <kernel/thread.h>
#include <libfdt.h>
#include <platform.h>
#include <platform/clock.h>
#include <platform/iomap.h>
#include <reg.h>
#include <spmi.h>
#include <stdlib.h>
#include <string.h>
#include <lk2nd/util/mmu.h>
#include "../../lk2nd/device/device.h"
#include "observer.h"

#if !SPMI_CORE_V2 || !MDP3 || !WITH_LK2ND_DEVICE_2ND || WITH_DEBUG_UART || \
	PON_VIB_SUPPORT || ENABLE_NANDWRITE || WITH_LK2ND_BOOT || WDOG_SUPPORT
#error Unexpected Y560 observer build
#endif

extern unsigned font5x12[]; /* dev/fbcon/font5x12.h, Android Open Source Project */
static uint8_t *screen;
static unsigned pitch, bytes;

static int setup_screen(void)
{
	static const unsigned bpp[] = {3, 2, 4, 0};
	const void *tree;
	int node;
	uint32_t base, config;

	if (board_platform_id() != 245 || board_hardware_id() != 11 ||
	    board_hardware_subtype() != 8)
		return 0;
	tree = lk2nd_device2nd_init();
	if (!tree || !lk2nd_dev.panel.name || strcmp(lk2nd_dev.panel.name,
	    "qcom,dsi_panel_hx8379c_txd_hsd4p5_fwvga_video"))
		return 0;
	node = fdt_path_offset(tree, "/lk2nd/huawei-y560");
	if (node < 0 || fdt_node_check_compatible(tree, node, "huawei,y560") ||
	    !(readl(MDP_GDSCR) & GDSC_POWER_ON_BIT))
		return 0;
	base = readl(MDP_DMA_P_BUF_ADDR);
	config = readl(MDP_DMA_P_CONFIG);
	pitch = readl(MDP_DMA_P_BUF_Y_STRIDE);
	bytes = bpp[(config >> 25) & 3];
	if (!valid_display(base, readl(MDP_DMA_P_SIZE), pitch, readl(MDP_DMA_P_OUT_XY),
			   config, bytes) || !lk2nd_mmu_map_ram_dynamic("Y560", base, pitch * 854))
		return 0;
	screen = (uint8_t *)base;
	memset(screen, 0, pitch * 854);
	return 1;
}

/* Raw pitch includes padding. Limit every line to 25 18x36 character cells. */
static void line(unsigned row, const char *text)
{
	unsigned n, x, y, c;
	if (row >= 20)
		return;
	uint8_t *start = screen + (20 + 40 * row) * pitch;
	memset(start, 0, pitch * 36);
	for (n = 0; n < 25 && text[n]; n++) {
		c = (unsigned char)text[n];
		if (c < 32 || c > 126)
			continue;
		for (y = 0; y < 36; y++) {
			unsigned bits = font5x12[(c - 32) * 2 + y / 18] >> ((y / 3 % 6) * 5);
			for (x = 0; x < 5; x++)
				if ((bits >> x) & 1)
					memset(start + y * pitch + (15 + 18*n + 3*x) * bytes,
					       255, 3 * bytes);
		}
	}
}

static void flush_screen(void)
{
	arch_clean_invalidate_cache_range((addr_t)screen, pitch * 854);
}

static void report(unsigned row, const struct sample *s)
{
	const uint8_t *v = s->v;
	char buf[48];
	if (s->failed) {
		unsigned i;
		for (i = 1; i < 5; i++)
			line(row+i, "");
		snprintf(buf, sizeof(buf), "ERROR %04x %s", (unsigned)s->failed, s->error);
		line(row, buf);
		return;
	}
	snprintf(buf, sizeof(buf), "USB CHG CTL  %02x %02x %02x", v[USB_RT], v[CHG_RT], v[CHG_CTL]);
	line(row, buf);
	snprintf(buf, sizeof(buf), "BTC TMP REF  %02x %02x %02x", v[BTC], v[TEMP], v[THERM_REF]);
	line(row+1, buf);
	snprintf(buf, sizeof(buf), "TIM MAX EOC  %02x %02x %02x", v[TIMER_EN], v[TIMER_MAX], v[EOC]);
	line(row+2, buf);
	snprintf(buf, sizeof(buf), "CWD BDN PWD  %02x %02x %02x", v[CHG_WD], v[BOOT_DONE], v[PON_WD]);
	line(row+3, buf);
	snprintf(buf, sizeof(buf), "REV PS EN RB  %02x %02x %02x %02x", v[PON_REV], v[HOLD_TYPE],
		 v[HOLD_EN], v[REASON]);
	line(row+4, buf);
}

static void show_trace(const struct trace *t, const struct sample *s, unsigned ms,
		       const char *stop)
{
	char buf[48], usb[12] = "-", fast[12] = "-";
	snprintf(buf, sizeof(buf), "B: +%u ms / HEX", ms);
	line(8, buf);
	report(9, s);
	if (s->failed) {
		line(14, "USB ? FAST ? BTC ?");
	} else {
		snprintf(buf, sizeof(buf), "USB %u FAST %u BTC %u",
			 (s->v[USB_RT] >> 1) & 1, (s->v[CHG_RT] >> 5) & 1, s->v[BTC] >> 7);
		line(14, buf);
	}
	if (t->usb_clear)
		snprintf(usb, sizeof(usb), "%u", t->usb_clear_ms);
	if (t->fast_clear)
		snprintf(fast, sizeof(fast), "%u", t->fast_clear_ms);
	snprintf(buf, sizeof(buf), "OFF ms U:%s F:%s", usb, fast);
	line(15, buf);
	line(16, reset_status(s));
	if (t->changed)
		snprintf(buf, sizeof(buf), "ZMIANA: %04x", (unsigned)t->changed);
	else
		snprintf(buf, sizeof(buf), "PROBKI: %u", t->count);
	line(17, buf);
	line(18, stop ? stop : t->watching ? "OBSERWACJA PO USB" : "ODLACZ KABEL TERAZ");
	line(19, "NIE PODLACZAJ USB");
	flush_screen();
}

void y560_probe(void);
void y560_probe(void)
{
	struct trace trace = {0};
	struct sample sample = {0};
	char buf[48];
	unsigned start, n;
	if (!setup_screen())
		return;
	line(0, "Y560 P15 - ODLACZ USB");
	snprintf(buf, sizeof(buf), "FB %08x %u %u", (unsigned)screen, pitch, bytes * 8);
	line(1, buf);
	line(2, "A: START / RAW HEX");
	flush_screen();
	start = current_time();
	for (n = 0; n < MAX_SAMPLES; n++) {
		unsigned ms;
		const char *stop;
		if (n)
			thread_sleep(STEP_MS);
		capture(&sample);
		ms = (unsigned)current_time() - start;
		if (!n)
			report(3, &sample);
		stop = update_trace(&trace, &sample, ms);
		show_trace(&trace, &sample, ms, stop);
		if (stop)
			break;
	}
	/* All outcomes return to LK idle. No PS_HOLD, PMIC write or handoff. */
}

/* SPDX-License-Identifier: BSD-3-Clause */
/* AI-assisted. Read-only precondition, not a battery protection mechanism. */
#include <debug.h>
#include <arch/ops.h>
#include <bits.h>
#include <kernel/thread.h>
#include <platform.h>
#include <platform/clock.h>
#include <platform/iomap.h>
#include <reg.h>
#include <spmi.h>
#include <stdlib.h>
#include <string.h>
#include <lk2nd/util/mmu.h>
#include "observer.h"

static struct trace unplugged;
static unsigned started;

int y560_check_sd_power(int final);
int y560_check_sd_power(int final)
{
	struct sample sample = {0};
	const char *result;
	(void)reset_status;
	(void)valid_display;
	if (final) {
		/* Require another identical reading after file loading and DT fixups. */
		return unplugged.watching && !unplugged.changed &&
			(unsigned)(current_time() - started) <= 30000 &&
			capture(&sample) &&
			!memcmp(sample.v, unplugged.reference.v, sizeof(sample.v));
	}
	if (unplugged.count)
		return 0;
	started = current_time();
	do {
		if (unplugged.count)
			thread_sleep(STEP_MS);
		/* Reject even the transient 05 reading. The operator must unplug
		 * before selecting SD. Keep all P15 identity and timing checks. */
		if (!capture(&sample) || sample.v[USB_RT] != 0x04 ||
		    sample.v[CHG_RT] != 0 || (sample.v[REASON] & 0xfc) ||
		    (sample.v[PON_WD] & 0x80) || !(sample.v[TIMER_EN] & 0x80))
			return 0;
		result = update_trace(&unplugged, &sample, current_time() - started);
		if (unplugged.changed)
			return 0;
	} while (!result);
	return !strcmp(result, "STOP: KONIEC POMIARU");
}

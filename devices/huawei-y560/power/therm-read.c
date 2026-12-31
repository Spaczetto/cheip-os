// SPDX-License-Identifier: GPL-2.0-only
/* AI-assisted single sample for the isolated Y560 diagnostic tree. */
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "therm.h"

static int attribute(int dir, const char *name, char value[32])
{
	int fd = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return 0;
	ssize_t n = read(fd, value, 32);
	if (close(fd) || n < 2 || n == 32 || value[n-1] != '\n' ||
	    memchr(value, '\0', n) || memchr(value, '\n', n-1))
		return 0;
	value[n-1] = 0;
	return 1;
}

static int label(int dir, const char *name, const char *expected)
{
	char buf[32];
	return attribute(dir, name, buf) && !strcmp(buf, expected);
}

static int code(int dir, const char *name, int *out)
{
	char buf[32];
	int n = 0;
	if (!attribute(dir, name, buf) || strlen(buf) > 5)
		return 0;
	for (int i = 0; buf[i]; i++) {
		if (buf[i] < '0' || buf[i] > '9')
			return 0;
		n = n * 10 + buf[i] - '0';
	}
	if (n > 65535)
		return 0;
	*out = n;
	return 1;
}

static int references(int dir, struct references *r)
{
	return code(dir, "in_voltage14_raw", &r->gnd) &&
	       code(dir, "in_voltage15_raw", &r->vdd) &&
	       code(dir, "in_voltage9_raw", &r->low) &&
	       code(dir, "in_voltage10_raw", &r->high) && valid_refs(*r);
}

static int sample(int dir, int *out)
{
	struct timespec start, end;
	struct references a, b;
	int raw;
	if (!label(dir, "in_voltage9_label", "y560-ref625") ||
	    !label(dir, "in_voltage10_label", "y560-ref1250") ||
	    !label(dir, "in_voltage14_label", "y560-gnd") ||
	    !label(dir, "in_voltage15_label", "y560-vdd") ||
	    !label(dir, "in_voltage48_label", "y560-batt-therm") ||
	    clock_gettime(CLOCK_BOOTTIME, &start) ||
	    !references(dir, &a) || !code(dir, "in_voltage48_raw", &raw) ||
	    !references(dir, &b) || clock_gettime(CLOCK_BOOTTIME, &end))
		return 0;
	long long elapsed = (end.tv_sec - start.tv_sec) * 1000000000LL +
			    end.tv_nsec - start.tv_nsec;
	return elapsed >= 0 && elapsed <= 500000000 && therm_sample(a, raw, b, out);
}

#ifndef Y560_HOST_TEST
int main(void)
{
	/* No other IIO devices expected in the dedicated test configuration. */
	int dir = open("/sys/bus/iio/devices/iio:device0", O_RDONLY | O_DIRECTORY);
	int t;
	int ok = dir >= 0 && sample(dir, &t);
	if (dir >= 0)
		close(dir);
	if (!ok) {
		puts("Battery temperature unavailable");
		return 1;
	}
	printf("Battery estimate: %d tenths C (diagnostic only)\n", t);
	return 0;
}
#endif

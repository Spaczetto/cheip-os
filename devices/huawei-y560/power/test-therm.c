// SPDX-License-Identifier: GPL-2.0-only
/* Test the actual reader against synthetic files, never against sysfs. */
#define Y560_HOST_TEST
#include "therm-read.c"
#include <assert.h>
#include <stdlib.h>

static void put(int dir, const char *name, const char *value)
{
	int fd = openat(dir, name, O_CREAT | O_TRUNC | O_WRONLY | O_NOFOLLOW, 0600);
	assert(fd >= 0);
	assert(write(fd, value, strlen(value)) == (ssize_t)strlen(value));
	assert(!close(fd));
}

int main(void)
{
	int t = 0;
	for (int i = 0; i <= 64; i++) {
		assert(!i || skuc_mv[i] < skuc_mv[i-1]);
		assert(skuc_decic(skuc_mv[i], &t) && t == -400 + 20*i);
	}
	assert(skuc_decic(900, &t) && t == 250);
	assert(skuc_decic(877, &t) && t == 263);
	assert(!skuc_decic(1710, &t) && !skuc_decic(211, &t));
	struct references r = {24576, 43008, 30976, 37376}, bad = r;
	assert(therm_sample(r, 33792, r, &t) && t == 250);
	for (int i = 0; i <= 65535; i++) {
		int valid = therm_sample(r, i, r, &t);
		if (i <= r.gnd || i >= r.vdd)
			assert(!valid);
		if (valid)
			assert(t >= -400 && t <= 880);
	}
	bad.vdd = 0;
	assert(!therm_sample(r, 33792, bad, &t));
	bad = r;
	bad.gnd += 65;
	assert(valid_refs(bad) && !therm_sample(bad, 33792, r, &t));
	bad = r;
	bad.high = bad.low;
	assert(!therm_sample(r, 33792, bad, &t));
	bad.high = 35000;
	assert(!therm_sample(r, 33792, bad, &t));

	char tmp[] = "./mock-iio-XXXXXX";
	assert(mkdtemp(tmp));
	int dir = open(tmp, O_RDONLY | O_DIRECTORY);
	assert(dir >= 0 && !sample(dir, &t));
	put(dir, "in_voltage9_label", "y560-ref625\n");
	put(dir, "in_voltage10_label", "y560-ref1250\n");
	put(dir, "in_voltage14_label", "y560-gnd\n");
	put(dir, "in_voltage15_label", "y560-vdd\n");
	put(dir, "in_voltage48_label", "y560-batt-therm\n");
	put(dir, "in_voltage9_raw", "30976\n");
	put(dir, "in_voltage10_raw", "37376\n");
	put(dir, "in_voltage14_raw", "24576\n");
	put(dir, "in_voltage15_raw", "43008\n");
	assert(!sample(dir, &t));
	const char *invalid[] = {"", "0\n", "33792", "33792\n0\n", "-1\n", "65536\n",
				 "1234567\n", "43008\n", "24576\n", "0x8400\n"};
	for (unsigned i = 0; i < sizeof(invalid)/sizeof(*invalid); i++) {
		put(dir, "in_voltage48_raw", invalid[i]);
		assert(!sample(dir, &t));
	}
	put(dir, "in_voltage48_raw", "33792\n");
	assert(sample(dir, &t) && t == 250);
	put(dir, "in_voltage48_label", "die_temp\n");
	assert(!sample(dir, &t));
	close(dir);
	puts("Synthetic IIO and SKUC tests passed; no hardware tested");
	return 0;
}

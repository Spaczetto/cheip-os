// SPDX-License-Identifier: GPL-2.0-only
/* Freestanding ARM EABI PID 1. No shell, helpers, writable mounts or log files. */
#include <asm/unistd.h>
#include <linux/reboot.h>

static long call(long nr, long a, long b, long c, long d, long e)
{
	register long r0 asm("r0") = a, r1 asm("r1") = b, r2 asm("r2") = c;
	register long r3 asm("r3") = d, r4 asm("r4") = e, r7 asm("r7") = nr;
	asm volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3),
		     "r"(r4), "r"(r7) : "memory", "cc");
	return r0;
}

static void show(const char *text)
{
	long size = 0;
	while (text[size])
		size++;
	call(__NR_write, 1, (long)text, size, 0, 0);
}

static int read_value(const char *path, char *buf)
{
	long fd = call(__NR_openat, -100, (long)path, 0, 0, 0);
	if (fd < 0)
		return 0;
	long n = call(__NR_read, fd, (long)buf, 31, 0, 0);
	call(__NR_close, fd, 0, 0, 0, 0);
	if (n < 2 || buf[n - 1] != '\n')
		return 0;
	buf[n - 1] = 0;
	return 1;
}

static int same(const char *a, const char *b)
{
	while (*a && *a == *b)
		a++, b++;
	return *a == *b;
}

static int temperatures(void)
{
	const char prefix[] = "/sys/class/thermal/thermal_zone";
	char type[] = "/sys/class/thermal/thermal_zone0/type";
	char temp[] = "/sys/class/thermal/thermal_zone0/temp";
	char buf[32];
	int found = 0;

	for (int i = 0; i < 10; i++) {
		type[sizeof(prefix) - 1] = temp[sizeof(prefix) - 1] = '0' + i;
		if (!read_value(type, buf))
			continue;
		int group = same(buf, "cpu0-2-thermal") ? 1 :
			    same(buf, "cpu1-3-thermal") ? 2 : 0;
		if (!group)
			continue;
		if ((found & group) || !read_value(temp, buf))
			return 0;
		int value = 0;
		for (int j = 0; buf[j]; j++) {
			if (j >= 5 || buf[j] < '0' || buf[j] > '9')
				return 0;
			value = 10 * value + buf[j] - '0';
		}
		if (value <= 0 || value >= 60000)
			return 0;
		found |= group;
		show(group == 1 ? " CPU0/2: " : " CPU1/3: ");
		show(buf);
		show(" mC");
	}
	show("\n");
	return found == 3;
}

__attribute__((noreturn)) void _start(void)
{
	const long second[2] = { 1, 0 };
	char name[32];
	show("\033[2J\033[HHuawei Y560-L01 | Linux 6.12.1 | RAM diagnostic\n"
	     "PID 1 reached. No MMC, network or USB drivers.\n"
	     "Battery protection UNKNOWN. Do not rely on charging.\n"
	     "Restart requested after at most 15 samples.\n");
	/* MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC */
	if (call(__NR_mount, (long)"sysfs", (long)"/sys", (long)"sysfs", 15, 0) ||
	    !read_value("/sys/class/graphics/fb0/name", name)) {
		show("Missing sysfs or fb0.\n");
	} else {
		show("Framebuffer: ");
		show(name);
		show("\n");
		for (int i = 0; i < 15; i++) {
			if (!temperatures()) {
				show("CPU reading missing or outside (0, 60 C).\n");
				break;
			}
			if (call(__NR_nanosleep, (long)second, 0, 0, 0, 0))
				break;
		}
	}
	show("Requesting normal restart.\n");
	call(__NR_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
	     LINUX_REBOOT_CMD_RESTART, 0, 0);
	show("Restart failed. Use hardware reset.\n");
	for (;;)
		call(__NR_pause, 0, 0, 0, 0, 0);
}

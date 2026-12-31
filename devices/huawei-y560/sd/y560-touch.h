/* SPDX-License-Identifier: BSD-3-Clause */
/* AI-assisted. Only for the SHA-256-pinned 52605429243 device tree. */
#include <libfdt.h>

static bool y560_touch(void *tree, unsigned capacity)
{
	const char *path = "/soc@0/i2c@78b9000/touchscreen@38";
	const fdt32_t *p;
	fdt32_t vcc, iovcc;
	int node, len;

	if (fdt_check_header(tree) || fdt_totalsize(tree) != Y560_SD_TREE ||
	    capacity < Y560_SD_TREE + 256 ||
	    fdt_open_into(tree, tree, Y560_SD_TREE + 256))
		return false;
	node = fdt_path_offset(tree, path);
	if (node < 0 || fdt_node_check_compatible(tree, node, "edt,ft5x36") ||
	    fdt_stringlist_search(tree, node, "status", "disabled") != 0)
		return false;

	/* Copy the existing L17 and L6 references before moving any properties. */
	p = fdt_getprop(tree, node, "vdd-supply", &len);
	if (!p || len != 4 || fdt32_to_cpu(*p) != 0x4c)
		return false;
	vcc = *p;
	p = fdt_getprop(tree, node, "vddio-supply", &len);
	if (!p || len != 4 || fdt32_to_cpu(*p) != 0x4b)
		return false;
	iovcc = *p;

	/* FT6x36 family, two contacts. Keep GPIOs, axes and rail settings. */
	return !fdt_delprop(tree, node, "vdd-supply") &&
	       !fdt_delprop(tree, node, "vddio-supply") &&
	       !fdt_setprop(tree, node, "vcc-supply", &vcc, sizeof(vcc)) &&
	       !fdt_setprop(tree, node, "iovcc-supply", &iovcc, sizeof(iovcc)) &&
	       !fdt_setprop_string(tree, node, "compatible", "focaltech,ft6236") &&
	       !fdt_setprop_string(tree, node, "status", "okay") &&
	       !fdt_pack(tree) && !fdt_check_header(tree);
}

/* SPDX-License-Identifier: BSD-3-Clause */
/* Shared display checks for the dedicated Y560 builds of aboot.c. */
#include "../../lk2nd/device/device.h"
#ifndef Y560_SD
#include "y560-payload.h"
#endif

#if !LK2ND_FORCE_FASTBOOT || !ABOOT_STANDALONE || !DEVICE_TREE || \
	ABOOT_FORCE_KERNEL_ADDR != 0x80008000 || ABOOT_FORCE_TAGS_ADDR != 0x82500000 || \
	ABOOT_FORCE_RAMDISK_ADDR != 0x82700000 || SCRATCH_ADDR != 0x90100000
#error Unexpected Y560 diagnostic loader configuration
#endif

static bool y560_display(void)
{
	struct fbcon_config *fb = fbcon_display();
	return lk2nd_dev.compatible && !strcmp(lk2nd_dev.compatible, "huawei,y560") &&
		lk2nd_dev.panel.name && !strcmp(lk2nd_dev.panel.name,
			"qcom,dsi_panel_hx8379c_txd_hsd4p5_fwvga_video") &&
		fb && fb->width == 480 && fb->height == 854 &&
		fb->stride >= 480 && fb->stride <= 512 &&
		(fb->bpp == 16 || fb->bpp == 24 || fb->bpp == 32) &&
		!((uintptr_t)fb->base & 4095) && (uintptr_t)fb->base >= 0x83000000 &&
		(uintptr_t)fb->base <= 0x83c00000 - fb->stride * (fb->bpp / 8) * 854;
}

#ifndef Y560_SD
static bool y560_payload(void *data, unsigned size)
{
	uint32_t digest[8];
	if (!y560_display() || size != Y560_SIZE || data != target_get_scratch_address())
		return false;
	target_crypto_init_params();
	return hash_find(data, size, (void *)digest, CRYPTO_AUTH_ALG_SHA256) ==
		CRYPTO_SHA_ERR_NONE && !memcmp(digest, y560_sha256, sizeof(digest));
}
#endif

static bool y560_cell(const void *tree, int node, const char *name, uint32_t value)
{
	int len;
	const fdt32_t *p = fdt_getprop(tree, node, name, &len);
	return p && len == 4 && fdt32_to_cpu(*p) == value;
}

static bool y560_range(const void *tree, int node, uint32_t base, uint32_t size)
{
	int len;
	const fdt32_t *p = fdt_getprop(tree, node, "reg", &len);
	return p && len == 8 && fdt32_to_cpu(p[0]) == base && fdt32_to_cpu(p[1]) == size;
}

static bool y560_handoff(const void *tree)
{
	struct fbcon_config *fb = fbcon_display();
	const char *format;
	int node, mem, chosen, len;
	uint32_t stride, base, ph;

	if (!y560_display() || fdt_check_header(tree) ||
	    fdt_totalsize(tree) > 0x200000 || fdt_node_check_compatible(tree, 0, "huawei,y560"))
		return false;
	chosen = fdt_path_offset(tree, "/chosen");
	node = fdt_node_offset_by_compatible(tree, -1, "simple-framebuffer");
	if (chosen < 0 || node < 0 || fdt_parent_offset(tree, node) != chosen ||
#ifdef Y560_SD
	    !y560_cell(tree, chosen, "linux,initrd-start", Y560_SD_RAM) ||
	    !y560_cell(tree, chosen, "linux,initrd-end", Y560_SD_RAM + Y560_SD_CPIO))
#else
	    !y560_cell(tree, chosen, "linux,initrd-start", ABOOT_FORCE_RAMDISK_ADDR) ||
	    !y560_cell(tree, chosen, "linux,initrd-end", ABOOT_FORCE_RAMDISK_ADDR + Y560_CPIO))
#endif
		return false;
	stride = fb->stride * (fb->bpp / 8);
	base = (uintptr_t)fb->base;
	format = fb->bpp == 16 ? "r5g6b5" : fb->bpp == 24 ? "r8g8b8" : "x8r8g8b8";
	if (!y560_cell(tree, node, "width", 480) || !y560_cell(tree, node, "height", 854) ||
	    !y560_cell(tree, node, "stride", stride) || !y560_range(tree, node, base, stride * 854) ||
	    fdt_stringlist_search(tree, node, "format", format) != 0 ||
	    fdt_stringlist_search(tree, node, "status", "okay") != 0)
		return false;
	fdt_for_each_subnode(mem, tree, fdt_path_offset(tree, "/reserved-memory")) {
		if (!y560_range(tree, mem, base, stride * 854))
			continue;
		ph = fdt_get_phandle(tree, mem);
		return ph && y560_cell(tree, node, "memory-region", ph) &&
			fdt_getprop(tree, mem, "no-map", &len) && len == 0;
	}
	return false;
}

#ifndef Y560_SD
static void y560_publish_display(void)
{
	static char info[64];
	struct fbcon_config *fb = fbcon_display();
	if (y560_display())
		snprintf(info, sizeof(info), "%08x %ux%u stride=%u bpp=%u",
			 (unsigned)fb->base, fb->width, fb->height, fb->stride, fb->bpp);
	fastboot_publish("y560:display", info[0] ? info : "blocked");
}
#endif

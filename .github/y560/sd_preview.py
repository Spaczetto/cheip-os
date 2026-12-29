"""Build a small, uncompressed newc from signed Nura package contents.

AI-assisted. Never extract archive paths to the host or execute ARM files.
"""
import ctypes
import re
import stat
import struct
import zlib


def unpack(payload):
    lib = ctypes.CDLL("libzstd.so.1")
    lib.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.c_char_p, ctypes.c_size_t]
    lib.ZSTD_decompress.restype = ctypes.c_size_t
    buf = ctypes.create_string_buffer(64 << 20)
    size = lib.ZSTD_decompress(buf, len(buf), payload, len(payload))
    if size > len(buf):
        raise ValueError("Invalid or oversized Nura archive")
    return parse(buf[:size])


def parse(data):
    files = {}
    pos = 0
    while pos + 110 <= len(data):
        header = data[pos:pos+110]
        if not re.fullmatch(b"070701[0-9a-fA-F]{104}", header):
            raise ValueError("Expected newc")
        fields = [int(header[i:i+8], 16) for i in range(6, 110, 8)]
        mode, size, n = fields[1], fields[6], fields[11]
        pos += 110
        if not 1 <= n <= 4096 or data[pos+n-1:pos+n] != b"\0":
            raise ValueError("Bad newc filename")
        name = data[pos:pos+n-1].decode().removeprefix("./")
        pos = (pos+n+3) & ~3
        if pos + size > len(data) or name in files:
            raise ValueError("Short or duplicate newc entry")
        if name == "TRAILER!!!":
            if size or any(data[pos:]):
                raise ValueError("Unexpected second archive")
            return files
        files[name] = (mode, data[pos:pos+size])
        pos = (pos+size+3) & ~3
    raise ValueError("Missing newc trailer")


def dependencies(body):
    """Resolve DT_NEEDED through PT_LOAD, without executing the program."""
    offset = struct.unpack_from("<I", body, 28)[0]
    stride, count = struct.unpack_from("<HH", body, 42)
    segments = [struct.unpack_from("<8I", body, offset+i*stride) for i in range(count)]
    dynamic, = [s for s in segments if s[0] == 2]
    entries = list(struct.iter_unpack("<II", body[dynamic[1]:dynamic[1]+dynamic[4]]))
    strings, = [v for tag, v in entries if tag == 5]
    load, = [s for s in segments if s[0] == 1 and s[2] <= strings < s[2]+s[4]]
    for tag, value in entries:
        if tag == 1:
            start = load[1] + strings - load[2] + value
            yield body[start:body.index(b"\0", start)].decode()


def preview(payload, script, boot, root):
    source = unpack(payload)
    files = {}
    for path in ("bin", "usr", "usr/bin", "lib", "dev", "proc", "sys",
                 "lower", "ram", "newroot"):
        files[path] = (stat.S_IFDIR | 0o755, b"")
    files["dev/console"] = (stat.S_IFCHR | 0o600, b"")
    files["init"] = (stat.S_IFREG | 0o755, script.replace(
        b"@BOOT_UUID@", boot.encode()).replace(b"@ROOT_UUID@", root.encode()))

    def binary(src, dst):
        mode, body = source[src]
        if not stat.S_ISREG(mode) or body[:6] != b"\x7fELF\x01\x01" or body[18:20] != b"\x28\x00":
            raise ValueError(f"Expected ARM ELF: {src}")
        files[dst] = (stat.S_IFREG | 0o755, body)

    binary("usr/bin/busybox", "bin/busybox")
    for tool in ("blkid", "switch_root"):
        binary("usr/bin/" + tool, "usr/bin/" + tool)
    libc = "ld-musl-armhf.so.1"
    binary("usr/lib/" + libc, "lib/" + libc)
    binary("usr/lib/libgcc_s.so.1", "lib/libgcc_s.so.1")
    files["lib/libc.musl-armv7.so.1"] = (stat.S_IFLNK | 0o777, libc.encode())
    for lib in ("libblkid.so.1", "libeconf.so.0"):
        mode, link = source["usr/lib/" + lib]
        if not stat.S_ISLNK(mode) or not re.fullmatch(re.escape(lib) + r"(\.\d+)+", link.decode()):
            raise ValueError(f"Unexpected library target: {lib}")
        binary("usr/lib/" + link.decode(), "lib/" + lib)

    for name, (mode, body) in files.items():
        if stat.S_ISREG(mode) and name != "init":
            for needed in dependencies(body):
                if "lib/" + needed not in files:
                    raise ValueError(f"{name} requires missing {needed}")

    raw = bytearray()
    for ino, (name, (mode, body)) in enumerate([*files.items(), ("TRAILER!!!", (0, b""))], 1):
        major, minor = (5, 1) if name == "dev/console" else (0, 0)
        fields = (ino, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1, 0, len(body),
                  0, 0, major, minor, len(name)+1, 0)
        raw += b"070701" + "".join(f"{v:08x}" for v in fields).encode()
        raw += name.encode() + b"\0"
        raw += bytes(-len(raw) % 4)
        raw += body
        raw += bytes(-len(raw) % 4)
    raw += bytes(-len(raw) % 512)
    if parse(raw) != files or len(raw) > 2 << 20:
        raise ValueError("Preview archive mismatch or excessive size")
    return bytes(raw)


def check_layout(kernel, initrd, tree, symbols):
    # Mirror ARMv7 lk2nd/boot/extlinux.c:choose_addrs. The SD target uses
    # a 47 MiB window with 1 MiB clear before the CM splash reservation.
    if not 0 < len(initrd) <= 2 << 20 or not 0 < len(tree) < 2 << 20:
        raise ValueError("Unexpected boot payload size")
    if not 0 < len(kernel) <= 12 << 20 or kernel[36:40] != bytes.fromhex("18286f01"):
        raise ValueError("Unexpected ARM zImage")
    start = 0x80008000
    ram = (0x82f00000 - len(initrd)) & ~4095
    tags = ram - (2 << 20)
    addresses = {sym: int(addr, 16) for addr, sym in re.findall(
        rb"^([0-9a-f]+) \w (_text|_end)$", symbols, re.M)}
    span = addresses[b"_end"] - addresses[b"_text"]
    for match in re.finditer(b"\x1f\x8b\x08", kernel):
        stream = zlib.decompressobj(31)
        try:
            size = len(stream.decompress(kernel[match.start():], 48 << 20))
        except zlib.error:
            continue
        if stream.eof and size > len(kernel):
            break
    else:
        raise ValueError("Missing complete gzip payload")
    # Budget one extra rounded zImage and 2 MiB for decompressor overhead.
    # This rejects bad builds; only the live loader can check the display.
    high = start + span + (len(kernel)//16 + 1)*16 + (2 << 20)
    if size > span or high > tags or ram + len(initrd) > 0x82f00000:
        raise ValueError("Boot files exceed the Y560 memory budget")
    print(f"SD layout estimate: kernel bound {high:#x}, DT {tags:#x}, "
          f"initrd {ram:#x}..{ram+len(initrd):#x}, splash from 0x83000000")

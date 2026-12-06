#!/usr/bin/env python3
"""LZSS decompressor matching FUN_8104d22c from the game's eboot.

Format (as read from the decompiled code):
  bytes 0-3   : little-endian decompressed size
  then        : groups of 1 flag byte + 8 items, flag bits read LSB first
                bit = 1 -> literal byte
                bit = 0 -> 2-byte match: b0 = pos low 8 bits,
                           b1 high nibble = pos high 4 bits,
                           b1 low nibble + 3 = length
  ring buffer : 4096 bytes, zero-filled, write cursor starts at 0xFEE

NOTE: this expects data that is ALREADY decrypted (if the game decrypts
sn.bin while loading, run that step first).
"""
import struct, sys

def lzss_decompress(data: bytes) -> bytes:
    size = struct.unpack_from('<I', data, 0)[0]
    ring = bytearray(4096)
    r = 0xFEE
    out = bytearray()
    i = 4
    flags = 0
    while len(out) < size and i < len(data):
        flags >>= 1
        if (flags & 0x100) == 0:
            flags = data[i] | 0xFF00
            i += 1
            if i >= len(data):
                break
        if flags & 1:
            c = data[i]; i += 1
            out.append(c); ring[r] = c; r = (r + 1) & 0xFFF
        else:
            if i + 1 >= len(data):
                break
            b0, b1 = data[i], data[i + 1]; i += 2
            pos = b0 | ((b1 >> 4) << 8)
            length = (b1 & 0xF) + 3
            for k in range(length):
                c = ring[(pos + k) & 0xFFF]
                out.append(c); ring[r] = c; r = (r + 1) & 0xFFF
                if len(out) >= size:
                    break
    return bytes(out)

if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    res = lzss_decompress(open(src, 'rb').read())
    open(dst, 'wb').write(res)
    print(f'wrote {len(res)} bytes')

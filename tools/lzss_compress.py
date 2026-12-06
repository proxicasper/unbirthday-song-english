#!/usr/bin/env python3
"""LZSS COMPRESSOR matching the game's decoder (FUN_8104d22c / unlzss.py).

Format: 4-byte little-endian decompressed size, then flag byte + 8 items (bit 1 = literal, bit 0 = 2-byte match);
match = 12-bit ring-buffer position + 4-bit (length-3); ring buffer 4096 bytes, zero-filled, write cursor starts 0xFEE.

    python lzss_compress.py in_decompressed.bin out_sn.bin
"""
import struct, sys

N, MIN_LEN, MAX_LEN, START = 4096, 3, 18, 0xFEE
MAX_DIST = 4095
CHAIN = 48          # how many earlier candidates to try per position (higher = smaller file, slower)


def compress(data: bytes) -> bytes:
    n = len(data)
    out = bytearray(struct.pack("<I", n))
    head = {}                     # 3-byte key -> list of earlier positions (most recent last)
    i = 0
    flags, flag_bit, group = 0, 0, bytearray()
    pending_pos = []

    def add(p):
        if p + 2 < n:
            head.setdefault(data[p:p + 3], []).append(p)

    def flush(force=False):
        nonlocal flags, flag_bit, group
        if flag_bit == 8 or (force and flag_bit):
            out.append(flags)
            out.extend(group)
            flags, flag_bit, group = 0, 0, bytearray()

    while i < n:
        best_len, best_dist = 0, 0
        if i + 2 < n:
            cands = head.get(data[i:i + 3])
            if cands:
                limit = min(MAX_LEN, n - i)
                tried = 0
                for q in reversed(cands):
                    d = i - q
                    if d > MAX_DIST:
                        break
                    L = 3
                    while L < limit and data[q + L] == data[i + L]:   # overlapping matches are allowed
                        L += 1
                    if L > best_len:
                        best_len, best_dist = L, d
                        if L == limit:
                            break
                    tried += 1
                    if tried >= CHAIN:
                        break
        if best_len >= MIN_LEN:
            pos = (START + i - best_dist) & 0xFFF
            group.append(pos & 0xFF)
            group.append(((pos >> 8) << 4) | (best_len - 3))
            step = best_len                                  # flag bit stays 0
        else:
            flags |= 1 << flag_bit
            group.append(data[i])
            step = 1
        flag_bit += 1
        for k in range(step):
            add(i + k)
        i += step
        flush()
    flush(force=True)
    out.extend(group) if group else None
    return bytes(out)


if __name__ == "__main__":
    raw = open(sys.argv[1], "rb").read()
    res = compress(raw)
    open(sys.argv[2], "wb").write(res)
    print(f"{len(raw)} -> {len(res)} bytes")

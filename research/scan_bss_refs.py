#!/usr/bin/env python3
"""Find addresses the game code builds with Thumb-2 MOVW/MOVT pairs (and literal words)
near the sn.bin decompression buffer, to estimate how big that buffer is.

    python3 research/scan_bss_refs.py <app0.elf>
"""
import struct, sys

BUF = 0x83d6ab5c
elf = open(sys.argv[1], 'rb').read()
CODE_OFF, CODE_VA, CODE_SZ = 0xe0, 0x81000000, 0xae258
code = elf[CODE_OFF:CODE_OFF + CODE_SZ]


def imm16(h1, h2):
    i = (h1 >> 10) & 1; imm4 = h1 & 0xf
    imm3 = (h2 >> 12) & 7; imm8 = h2 & 0xff
    return (imm4 << 12) | (i << 11) | (imm3 << 8) | imm8


addrs = {}
hw = struct.unpack_from(f'<{len(code) // 2}H', code)
movw = {}
for k in range(len(hw) - 1):
    h1, h2 = hw[k], hw[k + 1]
    rd = (h2 >> 8) & 0xf
    if h1 & 0xfbf0 == 0xf240:            # MOVW
        movw[rd] = (k, imm16(h1, h2))
    elif h1 & 0xfbf0 == 0xf2c0:          # MOVT
        if rd in movw and k - movw[rd][0] <= 16:
            value = (imm16(h1, h2) << 16) | movw[rd][1]
            addrs.setdefault(value, CODE_VA + 2 * k)
for k in range(0, len(code) - 3, 4):
    value = struct.unpack_from('<I', code, k)[0]
    addrs.setdefault(value, CODE_VA + k)

near = sorted(a for a in addrs if BUF - 0x100000 <= a <= BUF + 0x1400000)
print(f'buffer constant found: {BUF in addrs}')
before = [a for a in near if a < BUF][-3:]
after = [a for a in near if a > BUF][:8]
print('closest referenced addresses before:', [hex(a) for a in before])
print('closest referenced addresses after :', [f'{a:#x} (+{a - BUF:#x}) used at {addrs[a]:#x}' for a in after])

ORIG_END = BUF + 3390576
past = sorted(a for a in addrs if ORIG_END <= a <= ORIG_END + 0x400000 and a % 4 == 0)
print('aligned referenced addresses past the ORIGINAL script end:',
      [f'{a:#x} (room {a - ORIG_END:+#x}) at {addrs[a]:#x}' for a in past[:8]])

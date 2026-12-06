#!/usr/bin/env python3
"""Find Thumb-2 code that builds given addresses with MOVW/MOVT and print disassembly around it.

    venv/bin/python research/find_refs.py <app0.elf> 0x8109d16c [0x... ...]
"""
import struct, sys
import capstone

elf = open(sys.argv[1], 'rb').read()
CODE_OFF, CODE_VA, CODE_SZ = 0xe0, 0x81000000, 0xae258
code = elf[CODE_OFF:CODE_OFF + CODE_SZ]
targets = {int(a, 0) for a in sys.argv[2:]}
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)


def imm16(h1, h2):
    return ((h1 & 0xf) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xff)


hw = struct.unpack_from(f'<{len(code) // 2}H', code)
movw = {}
hits = []
for k in range(len(hw) - 1):
    h1, h2 = hw[k], hw[k + 1]
    rd = (h2 >> 8) & 0xf
    if h1 & 0xfbf0 == 0xf240:
        movw[rd] = (k, imm16(h1, h2))
    elif h1 & 0xfbf0 == 0xf2c0 and rd in movw and k - movw[rd][0] <= 16:
        value = (imm16(h1, h2) << 16) | movw[rd][1]
        if value in targets:
            hits.append((CODE_VA + 2 * movw[rd][0], value))
for addr, value in hits:
    print(f'=== {value:#x} built at {addr:#x}')
    start = addr - 0x30
    blob = code[start - CODE_VA:start - CODE_VA + 0x90]
    for ins in md.disasm(blob, start):
        print(f'  {ins.address:#x}: {ins.mnemonic} {ins.op_str}')

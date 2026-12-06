#!/usr/bin/env python3
"""Helpers for decoding the script bytecode (finding every instruction's length so jump targets can be relocated).

Run from the project folder. Needs: sn_installed.bin (or sn_decompressed.bin), occurrences.json, unlzss.py, repack.py,
opcode_lengths_partial.json (written back by `set`).

  python grammar_tools.py report            coverage of the current opcode table + the most common blocking opcodes
  python grammar_tools.py show 0x1d [N]     N example contexts for the first unknown opcode 0x1d (default 6)
  python grammar_tools.py try 0x1d          which length makes the most gaps parse completely (single unknown op only)
  python grammar_tools.py set 0x43=5 0x1a=5 record opcode lengths in opcode_lengths_partial.json

IDEA: instructions have a FIXED length per opcode byte. Text instructions are `45|47 ff ff NN 00` + cp932 string + NUL and
speaker names `46 0d 00` + string + NUL. The byte "gaps" between two consecutive text instructions must therefore tile
exactly with non-text instructions; that constraint is used to learn the lengths. Gaps = (end of one text instruction,
start of the next) and the sub-file start/end.
"""
from paths import path_of
import collections, json, os, re, sys
from repack import parse_index

LFILE = path_of('opcode_lengths_partial.json')


def load_L():
    with open(LFILE) as source:
        raw = json.load(source)
    return {int(k, 0): v for k, v in raw.items()}


def save_L(L):
    with open(LFILE, 'w') as destination:
        json.dump({f'0x{k:02x}': v for k, v in sorted(L.items())}, destination, indent=1)


def filter_speaker_anchors(d, subfile_start, fixed_ranges, candidates, L):
    fixed_ranges = sorted(fixed_ranges)
    accepted = []
    for start, end in sorted(candidates):
        if any(start < fixed_end and end > fixed_start for fixed_start, fixed_end in fixed_ranges):
            continue
        previous_ends = [
            range_end
            for range_start, range_end in (*fixed_ranges, *accepted)
            if range_end <= start
        ]
        cursor = max(previous_ends, default=subfile_start)
        result, _ = parse(d[cursor:start], L)
        if result != -1:
            accepted.append((start, end))
    return accepted


SF0_HEADER_LEN = 0x1c        # sub-file 0 starts with a 7-entry u32 entrypoint table
HEADER_LEN = 4               # sub-files 1..274 start with one u32 initial entrypoint
FOOTER_LEN = 16              # every script sub-file ends with a 16-byte record = row of the last (metadata) sub-file
ALIGN = 16                   # every sub-file start and size is 16-byte aligned (zero padding after the footer)


def subfile_layout(d, ents, f):
    """Non-bytecode parts of a sub-file, all offsets relative to its start.

    -> dict(header_len, header_pointers=[(field, target)], code_end, footer_end, size)
    Bytecode is [header_len, code_end); the footer record is [code_end, code_end + 16);
    zero padding follows to the 16-byte aligned size. The last sub-file is the metadata
    table itself: it has no bytecode (header_len == code_end == size).
    Raises ValueError when the bytes do not match this layout.
    """
    o, s, _ = ents[f]
    meta = len(ents) - 1
    if f == meta:
        return dict(header_len=s, header_pointers=[], code_end=s, footer_end=s, size=s)
    header_len = SF0_HEADER_LEN if f == 0 else HEADER_LEN
    if s < header_len + FOOTER_LEN:
        raise ValueError(f"sub-file {f} too small for header/footer")
    header_pointers = []
    for field in range(0, header_len, 4):
        header_pointers.append((field, int.from_bytes(d[o + field:o + field + 4], 'little')))
    if header_pointers[0][1] != header_len:
        raise ValueError(f"sub-file {f}: first entrypoint {header_pointers[0][1]:#x} != header length {header_len:#x}")
    if any(not header_len <= t < s for _, t in header_pointers):
        raise ValueError(f"sub-file {f}: header entrypoint outside the sub-file")
    mo, ms, _ = ents[meta]
    if (f + 1) * FOOTER_LEN > ms:
        raise ValueError(f"sub-file {f}: no metadata row")
    row = d[mo + f * FOOTER_LEN:mo + (f + 1) * FOOTER_LEN]
    found = []
    for pad in range(ALIGN):
        code_end = s - pad - FOOTER_LEN
        if code_end < header_len:
            break
        if (d[o + code_end:o + code_end + FOOTER_LEN] == row and d[o + code_end - 1] == 0x05
                and not any(d[o + code_end + FOOTER_LEN:o + s])):
            found.append(code_end)
    if len(found) != 1:
        raise ValueError(f"sub-file {f}: footer record not found exactly once ({len(found)})")
    code_end = found[0]
    if s % ALIGN or s - (code_end + FOOTER_LEN) >= ALIGN:
        raise ValueError(f"sub-file {f}: unexpected size/padding")
    return dict(header_len=header_len, header_pointers=header_pointers, code_end=code_end,
                footer_end=code_end + FOOTER_LEN, size=s)


def load_data(d=None):
    if d is None:
        if os.path.exists(path_of('sn_decompressed.bin')):
            d = open(path_of('sn_decompressed.bin'), 'rb').read()
        else:
            from unlzss import lzss_decompress
            d = lzss_decompress(open(path_of('sn_installed.bin'), 'rb').read())
    ents = parse_index(d)
    occ = json.load(open(path_of('occurrences.json'), encoding='utf-8'))
    text = collections.defaultdict(set)
    for v in occ.values():
        n = len(v['jp'].encode('cp932')) + 1
        for f, off in v['at']:
            if d[off - 5] in (0x45, 0x47) and d[off - 4:off - 2] in (b'\xff\xff', b'\x0a\x00'):
                text[f].add((off - 5, off + n))
    speaker_names = {v['speaker'] for v in occ.values() if v.get('speaker')}
    speakers = collections.defaultdict(list)
    for m in re.finditer(b'\x46\x0d\x00', d):
        st = m.start()
        if st < ents[0][0]:
            continue
        end = d.find(b'\x00', st + 3)
        if end < 0:
            continue
        try:
            speaker = d[st + 3:end].decode('cp932')
        except UnicodeDecodeError:
            continue
        if speaker in speaker_names:
            f = [i for i, (o, s, _) in enumerate(ents) if o <= st < o + s][0]
            speakers[f].append((st, end + 1))
    L = load_L()
    for f, (o, s, _) in enumerate(ents):
        text[f].update(filter_speaker_anchors(
            d, o, text[f], speakers[f], L
        ))
    segs = []
    for f, (o, s, _) in enumerate(ents):
        try:
            lay = subfile_layout(d, ents, f)
            code_start, code_end = o + lay['header_len'], o + lay['code_end']
        except ValueError:          # unknown layout: treat everything as bytecode (resizing then fails closed)
            code_start, code_end = o, o + s
        pos = code_start
        for a, b in sorted(text[f]):
            if a >= pos:
                segs.append((pos, a, f))
            pos = max(pos, b)
        segs.append((pos, code_end, f))
    segs = [x for x in segs if x[1] > x[0]]
    return d, ents, segs


def parse(sb, L):
    """-> (position of first unknown opcode or None if the gap tiles exactly, or -1 if it overruns, list of instructions)"""
    pos, ins = 0, []
    while pos < len(sb):
        op = sb[pos]
        if op == 0xff:
            pos += 1
            continue
        if op in (0x41, 0x85, 0xd6):          # (0x5f is a 1-byte opcode, NOT string-terminated: app0.elf 0x81035d70)
            end = sb.find(b'\x00', pos + 1)
            if end < 0:
                return -1, ins
            ins.append(sb[pos:end + 1].hex(' '))
            pos = end + 1
            continue
        if op in (0x45, 0x46, 0x47):
            if pos + 3 > len(sb) or sb[pos + 2] == 0x80:
                return pos, ins
            mode = int.from_bytes(sb[pos + 1:pos + 3], 'little')
            start = pos + 5 if mode in (10, 0xffff) else pos + 3
            end = sb.find(b'\x00', start)
            if end < 0:
                return -1, ins
            ins.append(sb[pos:end + 1].hex(' '))
            pos = end + 1
            continue
        if op in (0x27, 0x28, 0x29, 0xbd, 0xbc, 0xbe):
            start = pos + (3 if op in (0x28, 0xbd) else 5)
            end = sb.find(b'\x00', start)
            if end < 0:
                return -1, ins
            ins.append(sb[pos:end + 1].hex(' '))
            pos = end + 1
            continue
        if op in (0x90, 0xda):
            if pos + 3 > len(sb) or sb[pos + 2] == 0x80:
                return pos, ins
            mode = int.from_bytes(sb[pos + 1:pos + 3], 'little', signed=True)
            start = pos + (5 if mode in (10, -1) else 3)
            end = sb.find(b'\x00', start)
            if end < 0:
                return -1, ins
            ins.append(sb[pos:end + 1].hex(' '))
            pos = end + 1
            continue
        if op == 0xd9:
            if pos + 7 > len(sb):
                return -1, ins
            length = 8 if sb[pos + 3:pos + 5] == b'\xff\xff' else 7
            if pos + length > len(sb):
                return -1, ins
            ins.append(sb[pos:pos + length].hex(' '))
            pos += length
            continue
        if op == 0x86:
            start = pos + 5
            end = sb.find(b'\x00', start)
            if end < 0:
                return -1, ins
            ins.append(sb[pos:end + 1].hex(' '))
            pos = end + 1
            continue
        if op in (0x3e, 0xd3):
            if pos + 3 > len(sb) or sb[pos + 2] == 0x80:
                return pos, ins
            length = 5 if sb[pos + 1:pos + 3] == b'\xff\xff' else 3
            if pos + length > len(sb):
                return -1, ins
            ins.append(sb[pos:pos + length].hex(' '))
            pos += length
            continue
        if op == 0x38:
            if pos + 3 > len(sb):
                return -1, ins
            length = 4 if sb[pos + 1:pos + 3] == b'\xff\xff' else 3
            ins.append(sb[pos:pos + length].hex(' '))
            pos += length
            continue
        if op in (0x32, 0xc6):
            if pos + 7 > len(sb) or sb[pos + 4] == 0x80:
                return pos, ins
            count = int.from_bytes(sb[pos + 3:pos + 5], 'little', signed=True)
            end = pos + 7
            count = max(count, 0)
            if count > (len(sb) - end) // 11:
                return pos, ins
            for _ in range(count):
                start = end + 10
                terminator = sb.find(b'\x00', start)
                if terminator < 0:
                    return -1, ins
                end = terminator + 1
            ins.append(sb[pos:end].hex(' '))
            pos = end
            continue
        if op == 0x54:
            if pos + 9 > len(sb) or sb[pos + 6] == 0x80:
                return pos, ins
            count = int.from_bytes(sb[pos + 5:pos + 7], 'little', signed=True)
            end = pos + 9
            count = max(count, 0)
            if count > (len(sb) - end) // 3:
                return pos, ins
            for _ in range(count):
                terminator = sb.find(b'\x00', end + 2)
                if terminator < 0:
                    return -1, ins
                end = terminator + 1
            ins.append(sb[pos:end].hex(' '))
            pos = end
            continue
        if op == 0x31:
            if pos + 7 > len(sb):
                return -1, ins
            if sb[pos + 4] == 0x80:
                return pos, ins
            count = int.from_bytes(sb[pos + 3:pos + 5], 'little', signed=True)
            if count <= 0:
                end = pos + 7
                ins.append(sb[pos:end].hex(' '))
                pos = end
                continue
            if pos + 13 > len(sb):
                return -1, ins
            end = pos + 13
            for i in range(count):
                if i:
                    end += 6
                if end + 4 > len(sb):
                    return -1, ins
                end += 4
                terminator = sb.find(b'\x00', end)
                if terminator < 0:
                    return -1, ins
                end = terminator + 1
            ins.append(sb[pos:end].hex(' '))
            pos = end
            continue
        if op in (0x0e, 0xa3):                 # 0xa3 = alias of the 0x0e switch
            if pos + 5 > len(sb) or sb[pos + 4] == 0x80:
                return pos, ins
            count = int.from_bytes(sb[pos + 3:pos + 5], 'little', signed=True)
            if count <= 0:
                end = pos + 5
                ins.append(sb[pos:end].hex(' '))
                pos = end
                continue
            end = pos + 5 + count * 6
            if end > len(sb):
                return -1, ins
            ins.append(sb[pos:end].hex(' '))
            pos = end
            continue
        if op not in L:
            return pos, ins
        ins.append(sb[pos:pos + L[op]].hex(' '))
        pos += L[op]
    return (None if pos == len(sb) else -1), ins


def distinct(d, segs):
    u = {}
    for a, b, f in segs:
        u.setdefault(d[a:b], (a, b, f))
    return u


def report(d, ents, segs, L):
    u = distinct(d, segs)
    tiled = over = 0
    block = collections.Counter()
    for sb in u:
        p, _ = parse(sb, L)
        if p is None:
            tiled += 1
        elif p == -1:
            over += 1
        else:
            block[sb[p]] += 1
    print(f'{len(segs)} gaps ({sum(b - a for a, b, _ in segs)} bytes), {len(u)} distinct; known opcodes: {len(L)}')
    print(f'distinct gaps that tile exactly: {tiled}; overrun (a wrong length): {over}; blocked by an unknown opcode: {len(u) - tiled - over}')
    print('most common blocking opcodes:', [(hex(k), v) for k, v in block.most_common(10)])


def show(d, segs, L, op, n):
    u = distinct(d, segs)
    k = 0
    for sb in sorted(u, key=len):
        p, ins = parse(sb, L)
        if isinstance(p, int) and p >= 0 and sb[p] == op:
            print(f'gap {len(sb)} bytes | before: {" | ".join(ins[-2:])} || at op: {sb[p:p + 20].hex(" ")}')
            k += 1
            if k >= n:
                break


def try_op(d, segs, L, op):
    u = distinct(d, segs)
    score = collections.Counter()
    tot = 0
    for sb in u:
        p, _ = parse(sb, L)
        if isinstance(p, int) and p >= 0 and sb[p] == op:
            tot += 1
            for ln in range(1, 17):
                L2 = dict(L)
                L2[op] = ln
                if parse(sb, L2)[0] is None:
                    score[ln] += 1
    print(f'{tot} distinct gaps are blocked first by {hex(op)}; lengths that make them tile completely:', score.most_common(6))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    L = load_L()
    if cmd == 'set':
        for a in sys.argv[2:]:
            k, v = a.split('=')
            L[int(k, 0)] = int(v)
        save_L(L)
        print('saved', len(L), 'opcodes')
        sys.exit()
    d, ents, segs = load_data()
    if cmd == 'report':
        report(d, ents, segs, L)
    elif cmd == 'show':
        show(d, segs, L, int(sys.argv[2], 0), int(sys.argv[3]) if len(sys.argv) > 3 else 6)
    elif cmd == 'try':
        try_op(d, segs, L, int(sys.argv[2], 0))
    else:
        sys.exit(__doc__)

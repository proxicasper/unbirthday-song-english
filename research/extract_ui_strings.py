#!/usr/bin/env python3
"""List the Japanese UTF-8 strings inside the decrypted game executable (menus / system text).

    python3 research/extract_ui_strings.py <app0.elf> > data/ui_strings.tsv
Output columns: id, virtual address, byte length (without NUL), text.
"""
import re, sys

elf = open(sys.argv[1], 'rb').read()
SEGMENTS = [(0xe0, 0x81000000, 0xae258), (0xae340, 0x810af000, 0x27d28)]   # file offset, vaddr, size
JP = re.compile(r'[　-ヿ一-鿿＀-￯]')
print('id\taddress\tbytes\tjapanese')
n = 0
for file_off, vaddr, size in SEGMENTS:
    blob = elf[file_off:file_off + size]
    for m in re.finditer(rb'[^\x00]{3,}(?=\x00)', blob):
        try:
            text = m.group().decode('utf-8')
        except UnicodeDecodeError:
            continue
        if not JP.search(text) or any(ord(c) < 0x20 and c not in '\n' for c in text):
            continue
        print(f'U{n:03d}\t{vaddr + m.start():#x}\t{len(m.group())}\t{text.replace(chr(10), "\\n")}')
        n += 1

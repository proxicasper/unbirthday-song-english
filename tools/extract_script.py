#!/usr/bin/env python3
"""Extract the Japanese script from the INSTALLED (decrypted) sn.bin and build translation inputs.

    python extract_script.py sn_installed.bin                              (fresh ids T00000...)
    python extract_script.py sn_installed.bin --previous translation_input.tsv   (KEEP existing ids; new lines get new ids)

Needs unlzss.py in the same folder. Writes:
    sn_decompressed.bin    LZSS-decompressed archive (276 sub-files, 16-byte index entries: offset, size, 8 zero bytes)
    translation_input.tsv  id <tab> speaker <tab> japanese   (unique (speaker, line) pairs, story order)
    occurrences.json       id -> {speaker, jp, at: [[subfile, absolute_offset_in_decompressed_data], ...]}
    names_glossary.tsv     only written if it does not exist yet (never overwrites your edits)

How strings are found (heuristics, not a full bytecode parser):
  * text is null-terminated Shift-JIS (cp932); '%N' is the in-game line break
  * a string preceded by bytes 46 0d 00 is a SPEAKER NAME; the dialogue line follows within a few bytes
  * a line with no speaker name immediately before it is narration / inner monologue
  * binary fragments are rejected: private-use (gaiji) characters, half-width katakana, control bytes, mostly-ASCII
    strings, and the 4-byte '8f 80 .. .. 00 00 10 8f' constants that decode as 準+one kanji.
  * (v1 of this script wrongly dropped lines made mostly of '…' ellipses or short lines with %N; fixed here.)
"""
from paths import path_of
import argparse, collections, csv, json, os, re, struct, sys
from unlzss import lzss_decompress

MAX_NAME_TO_LINE_GAP = 60      # bytes between end of a name string and the start of its line
PUNCT = set('…―‥・’‘”“※')


def is_text(t):
    s = t.replace('%N', '')
    if len(s) < 2:
        return False
    asc, core = 0, False
    for c in s:
        o = ord(c)
        if 0xE000 <= o <= 0xF8FF or 0xFF61 <= o <= 0xFF9F or o < 0x20:
            return False
        if o < 0x80:
            asc += 1
        elif o >= 0x3000 or c in PUNCT or 0x2000 <= o <= 0x2BFF:
            if 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or c in '…―！？ー':
                core = True
        else:
            return False
    return core and asc / len(s) <= 0.25


def main(src, previous):
    data = lzss_decompress(open(src, 'rb').read())
    open(path_of('sn_decompressed.bin'), 'wb').write(data)
    first = struct.unpack_from('<I', data, 0)[0]
    ents = [struct.unpack_from('<II', data, i * 16) for i in range(first // 16)]
    pat = re.compile(rb'(?:[\x20-\x7e]|[\x81-\x9f\xe0-\xfc][\x40-\x7e\x80-\xfc]|[\xa1-\xdf])+\x00')
    items = []
    for fi, (o, s) in enumerate(ents):
        for m in pat.finditer(data[o:o + s]):
            raw = m.group(0)[:-1]
            try:
                t = raw.decode('cp932')
            except UnicodeDecodeError:
                continue
            off = o + m.start()
            end = off + len(raw) + 1
            if len(raw) == 4 and raw[:2] == b'\x8f\x80' and data[end + 1:end + 3] == b'\x10\x8f':
                continue                                     # binary constant, not text
            if not is_text(t):
                continue
            items.append(dict(file=fi, off=off, end=end, text=t, isname=data[off - 3:off] == b'\x46\x0d\x00'))
    items.sort(key=lambda x: x['off'])

    prev_ids, next_n = {}, 0
    if previous:
        for r in csv.reader(open(previous, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE):
            if len(r) >= 3 and r[0] != 'id':
                prev_ids[(r[1], r[2])] = r[0]
                next_n = max(next_n, int(re.sub(r'\D', '', r[0]) or 0) + 1)
    uniq, occ, names = collections.OrderedDict(), {}, collections.OrderedDict()
    prev = None
    for x in items:
        if x['isname']:
            names.setdefault(x['text'], None)
        else:
            sp = ''
            if prev and prev['isname'] and prev['file'] == x['file'] and x['off'] - prev['end'] <= MAX_NAME_TO_LINE_GAP:
                sp = prev['text']
            key = (sp, x['text'])
            if key not in uniq:
                if key in prev_ids:
                    uniq[key] = prev_ids[key]
                else:
                    uniq[key] = f'T{(next_n if previous else len(uniq)):05d}'
                    next_n += 1
                occ[uniq[key]] = dict(speaker=sp, jp=x['text'], at=[])
            occ[uniq[key]]['at'].append([x['file'], x['off']])
        prev = x

    with open(path_of('translation_input.tsv'), 'w', encoding='utf-8') as f:
        f.write('id\tspeaker\tjapanese\n')
        for (sp, t), i in uniq.items():
            f.write(f'{i}\t{sp}\t{t}\n')
    json.dump(occ, open(path_of('occurrences.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    if not os.path.exists(path_of('names_glossary.tsv')):
        with open(path_of('names_glossary.tsv'), 'w', encoding='utf-8') as f:
            f.write('id\tjapanese\tenglish\n')
            for i, t in enumerate(names):
                f.write(f'N{i:03d}\t{t}\t\n')
    spk = collections.Counter(v['speaker'] for v in occ.values())
    print(f'{len(uniq)} unique (speaker, line) pairs; {len(names)} distinct names; '
          f'{sum(1 for v in occ.values() if not v["speaker"])} narration lines; '
          f'{sum(len(v["at"]) for v in occ.values())} occurrences')
    print('top speakers:', spk.most_common(8))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('--previous', help='an earlier translation_input.tsv whose ids must be kept')
    a = ap.parse_args()
    main(a.src, a.previous)

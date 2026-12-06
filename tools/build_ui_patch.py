#!/usr/bin/env python3
"""Build a Vita3K memory patch that puts English menu/system text into the game executable.

    python3 tools/build_ui_patch.py [output.txt]     (default: builds/PCSG00912_ui_english.txt)

Reads data/ui_strings.tsv (addresses of the Japanese UTF-8 strings, from research/extract_ui_strings.py)
and translations/ui_translations.tsv (id<TAB>english). Each English string must fit in the Japanese
string's bytes; the rest is filled with NUL bytes, so nothing in the executable moves.
Install: copy the output into the "patch" folder next to Vita3K.exe (file name must contain PCSG00912).
Line format (Vita3K): <segment>:<offset from segment start> <byte> <byte> ...
"""
import csv, os, sys, textwrap

from paths import ROOT, path_of

SEGMENT0 = 0x81000000           # app0.elf text/rodata segment (all UI strings live here)
SEGMENT0_SIZE = 0xae258
DETAIL_WIDTH = 32               # Config "Detail" box: 32 chars per row, then it breaks mid-word (test 14)


def wrap_detail(text):
    """Word-wrap each %N-separated row of a Detail help text so the game never splits a word."""
    rows = []
    for row in text.split("%N"):
        rows += textwrap.wrap(row, DETAIL_WIDTH, break_on_hyphens=False) or [""]
    return "%N".join(rows)


def rd(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))[1:]


def main(out):
    strings = {r[0]: (int(r[1], 16), int(r[2]), r[3]) for r in rd(path_of("ui_strings.tsv"))}
    english = {r[0]: r[1] for r in rd(path_of("ui_translations.tsv")) if len(r) >= 2 and r[1].strip()}
    lines, too_long = ["# Un:BIRTHDAY SONG another record - English menu/system text", "[eboot.bin]"], []
    for sid, text in english.items():
        address, size, japanese = strings[sid]
        if "%N" in japanese:                 # Config help texts (shown in the Detail box)
            text = wrap_detail(text)
        raw = text.replace("\\n", "\n").encode("utf-8")
        if len(raw) > size:
            too_long.append(f"{sid}: {len(raw)} > {size} bytes: {text}")
            continue
        if not SEGMENT0 <= address < SEGMENT0 + SEGMENT0_SIZE:
            raise ValueError(f"{sid} is outside segment 0")
        payload = raw + b"\0" * (size + 1 - len(raw))       # also rewrite the terminating NUL
        lines.append(f"# {sid} {japanese[:40]}")
        lines.append(f"0:{address - SEGMENT0:#x} " + " ".join(f"{b:#04x}" for b in payload))
    if too_long:
        sys.exit("English too long (shorten it in translations/ui_translations.tsv):\n" + "\n".join(too_long))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {out}: {len(english)} strings")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "builds", "PCSG00912_ui_english.txt"))

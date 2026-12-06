#!/usr/bin/env python3
"""Build a patched sn.bin containing the ENGLISH script.

    python3 tools/build_patch.py game/sn_installed.bin builds/sn_patched.bin [--width 50]

Reads : translation_input.tsv, occurrences.json, translations.tsv (DeepL draft), polished.tsv (optional, wins over it),
        my_edits.tsv (optional: shortened lines that did not fit in 4 rows, id<TAB>english; replaces polished.tsv), unlzss/lzss_compress/repack
Writes: the patched sn.bin (copy it over ux0/app/PCSG00912/data/sn.bin - KEEP A BACKUP),
        reports/patch_report.tsv, and reports/subfile_build_status.tsv

What it does for every line that has an English translation:
  * converts the English to plain ASCII (curly quotes -> straight, '…' -> '...', accents dropped, '%' -> ' percent')
  * word-wraps it with the game's own line-break code %N at --width characters (the game auto-wraps at 56, mid-word)
  * replaces EVERY occurrence of the Japanese string in the script (strings are null-terminated; sizes/offsets are
    rewritten by repack.py)
It leaves alone: lines whose English has no letters (e.g. 「……」 stays as it is), the menu labels at the start of
sub-file 0, and the speaker NAME strings (still Japanese for now).
Each sub-file is processed independently: resize only when decoding, relocation, and a
post-build structural verification all pass (sub-files stay 16-byte aligned); otherwise use
in-place text, all-or-nothing per on-screen passage (a box is never half English, half
Japanese). See reports/subfile_build_status.tsv for the per-file result.
"""
from paths import path_of
import argparse, collections, csv, json, os, re, struct, sys, textwrap, unicodedata

from bytecode_relocator import _subfile_stream, discover_relocations, verify_resized_subfile
from unlzss import lzss_decompress
from lzss_compress import compress
from repack import apply_patches, parse_index
from grammar_tools import ALIGN, load_L, load_data, parse, subfile_layout

SUBS = {"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "—": " - ", "–": "-", "―": "-", "…": "...", "・": "-",
        "♪": "~", "♥": "", "♡": "", "☆": "", "★": "", "～": "~", "\u00a0": " ", "−": "-", "‐": "-", "%": " percent"}
MENU_LIMIT = 0x7000          # strings in sub-file 0 below this offset are debug/menu labels: do not touch
CENTER_WIDTH = 44            # max chars per row on centered pages (each row is its own centered text command)
ROW_BREAK = b"\x48\xff\xff"   # newline instruction between two text commands
NAME_BOX_WIDTH = 18          # speaker name box: 18 chars fit, the 19th wraps (test 14)


def to_ascii(s):
    s = s.replace("%N", " ")
    for k, v in SUBS.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if ord(c) < 128 and (c >= " "))
    return re.sub(r"\s+", " ", s).strip()


def wrap(s, width, max_lines=4):
    """Rows of at most `width` chars (50 fits the box, ending ~x=930 of 960); 4 rows fit (test 16).
    Only if 4 rows are not enough, try width + 2 (reaches the screen edge)."""
    for w in (width, width + 2):
        lines = textwrap.wrap(s, w, break_long_words=True, break_on_hyphens=False)
        if len(lines) <= max_lines:
            break
    return "%N".join(lines), len(lines)


def rd(p):
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def is_text_command(data, off):
    """True when the string at off is the payload of a `45|47 ff ff NN 00` text command."""
    return data[off - 5] in (0x45, 0x47) and data[off - 4:off - 2] in (b"\xff\xff", b"\x0a\x00")


def padding_patch(data, entries, file_index, text_patches):
    """Patch for the zero padding after the footer that keeps a resized sub-file 16-byte aligned."""
    start = entries[file_index][0]
    lay = subfile_layout(data, entries, file_index)
    delta = sum(len(new) - old_len for _, old_len, new in text_patches)
    old_pad = lay["size"] - lay["footer_end"]
    new_pad = -(lay["footer_end"] + delta) % ALIGN
    return (start + lay["footer_end"], old_pad, b"\x00" * new_pad)


def passage_groups(data, records, lengths):
    """Group a sub-file's text occurrences into on-screen passages.

    records: (offset, jp_len_incl_nul, ...) tuples; extra fields are carried along. Two consecutive
    strings belong to the same box when the bytes between them are only 0x48 instructions
    (e.g. `48 ff ff`) followed by the next 5-byte text command; a box ends with other code
    such as the `2d 08 00 02 00` click-wait.
    """
    groups = []
    for record in sorted(records, key=lambda r: r[0]):
        if groups:
            prev_off, prev_len = groups[-1][-1][:2]
            gap = data[prev_off + prev_len:record[0] - 5]
            result, ins = parse(gap, lengths) if gap else (None, [])
            if (gap and result is None and ins and all(i.startswith("48") for i in ins)
                    and is_text_command(data, record[0])):
                groups[-1].append(record)
                continue
        groups.append([record])
    return groups


def scan_subfile(data, entries, segments, lengths, file_index):
    """-> (offsets of strings shown on centered pages, [(name offset, length incl. NUL)] of speaker names).

    Centered pages start with opcode 0x85 (blank padding rows) and end with 0x49; on them each
    row is its own `47 ff ff NN 00` string joined by `48 ff ff` (Japanese never uses %N there).
    """
    start, size, _ = entries[file_index]
    gaps = [(a, b) for a, b, f in segments if f == file_index]
    tokens = _subfile_stream(data, start, size, gaps, lengths, subfile_layout(data, entries, file_index))
    centered, names, mode = set(), [], False
    for kind, offset, raw in tokens:
        absolute = start + offset
        if kind == "instruction" and raw[0] == 0x85:
            mode = True
        elif kind == "instruction" and raw[0] == 0x49:
            mode = False
        if raw[:3] == b"\x46\x0d\x00" and kind in ("text", "instruction"):
            end = data.find(b"\x00", absolute + 3)
            names.append((absolute + 3, end - absolute - 2))
        elif kind == "text" and raw[0] in (0x45, 0x47) and mode:
            centered.add(absolute + len(raw))
    return centered, names


def centered_rows(data, off, txt):
    """Bytes replacing a centered string: first row, then `48 ff ff` + same text command + row for each extra row."""
    rows = textwrap.wrap(txt, CENTER_WIDTH, break_long_words=True, break_on_hyphens=False)
    command = data[off - 5:off]
    out = rows[0].encode("ascii") + b"\x00"
    for row in rows[1:]:
        out += ROW_BREAK + command + row.encode("ascii") + b"\x00"
    return out, rows


def main(src, dst, width, subfiles=None, extra_edits=None):
    data = lzss_decompress(open(src, "rb").read())
    entries = parse_index(data)
    _, _, segments = load_data(data)
    lengths = load_L()
    selected_files = set(subfiles) if subfiles is not None else None
    occ = json.load(open(path_of("occurrences.json"), encoding="utf-8"))
    en = {r[0]: r[1] for r in rd(path_of("translations.tsv")) if len(r) >= 2}
    if os.path.exists(path_of("polished.tsv")):
        en.update({r[0]: r[1] for r in rd(path_of("polished.tsv")) if len(r) >= 2})
    if os.path.exists(path_of("my_edits.tsv")):       # YOUR hand edits win over everything: one line per row, id <TAB> english
        en.update({r[0]: r[1] for r in rd(path_of("my_edits.tsv")) if len(r) >= 2})
    if extra_edits:                           # test overrides (e.g. rulers); never stored with the translations
        en.update({r[0]: r[1] for r in rd(extra_edits) if len(r) >= 2})
    patches_by_file, report_rows, skipped = {}, {}, {
        "no letters": 0, "menu": 0, "no translation": 0,
        "passage kept Japanese (in-place fallback)": 0,
    }
    names = {}
    if os.path.exists(path_of("names_glossary.tsv")):
        for r in rd(path_of("names_glossary.tsv"))[1:]:
            if len(r) >= 3 and r[2].strip():      # optional 4th column: shorter form for the name box
                names[r[1]] = r[3] if len(r) >= 4 and r[3].strip() else r[2]
        too_long = {n: e for n, e in names.items() if len(to_ascii(e)) > NAME_BOX_WIDTH}
        if too_long:
            print(f"WARNING: names longer than {NAME_BOX_WIDTH} chars wrap in the name box "
                  f"(add a short form in the name_box column): {too_long}")
    scanned = {}
    for file_index in range(len(entries) - 1):
        if selected_files is None or file_index in selected_files:
            scanned[file_index] = scan_subfile(data, entries, segments, lengths, file_index)
    centered = set().union(*(c for c, _ in scanned.values())) if scanned else set()
    # every text occurrence per file: (offset, old_len, new bytes or None=keep as is, id, needs_english)
    all_occ, centered_ids = {}, set()
    for i, v in occ.items():
        jp = v["jp"].encode("cp932")
        raw = en.get(i)
        txt, status = None, "no translation"
        if raw:
            txt = to_ascii(raw)
            status = "ok" if re.search(r"[A-Za-z]", txt) else "no letters"
        for f, off in v["at"]:
            if selected_files is not None and f not in selected_files:
                continue
            new = None
            if status == "ok":
                if off in centered:
                    centered_ids.add(i)
                    new, rows = centered_rows(data, off, txt)
                    wrapped, nlines = "%N".join(rows), len(rows)
                else:
                    if is_text_command(data, off):
                        wrapped, nlines = wrap(txt, width)
                    else:             # choice-menu label inside a 0x31 switch: keep it on one line
                        wrapped, nlines = txt, 1
                    new = wrapped.encode("ascii") + b"\x00"
            if f == 0 and off < MENU_LIMIT:
                skipped["menu"] += 1
                continue
            assert data[off:off + len(jp) + 1] == jp + b"\x00", f"data mismatch for {i} at {off:#x}"
            if not entries[f][0] <= off or off + len(jp) + 1 > entries[f][0] + entries[f][1]:
                raise ValueError(f"occurrence {i} crosses sub-file {f}")
            if status != "ok":
                skipped[status] += 1
            # a line with no letters (e.g. 「……」) is language-neutral; an untranslated one is not
            all_occ.setdefault(f, []).append((off, len(jp) + 1, new, i, status == "no translation"))
            if new is not None:
                patches_by_file.setdefault(f, []).append(((off, len(jp) + 1, new), i))
                report_rows[i] = (i, nlines, len(txt), wrapped)

    # speaker names (46 0d 00 name 00), from data/names_glossary.tsv
    name_count, unknown_names = 0, collections.Counter()
    for f, (_, name_list) in scanned.items():
        for off, old_len in name_list:
            if f == 0 and off < MENU_LIMIT:
                continue
            jp_name = data[off:off + old_len - 1].decode("cp932")
            english = to_ascii(names.get(jp_name, ""))
            if not english:
                unknown_names[jp_name] += 1
                continue
            patches_by_file.setdefault(f, []).append(((off, old_len, english.encode("ascii") + b"\x00"), None))
            all_occ.setdefault(f, []).append((off, old_len, english.encode("ascii") + b"\x00", None, False))
            name_count += 1

    def file_patches(file_index):
        text = [patch for patch, _ in patches_by_file[file_index]]
        return text + [padding_patch(data, entries, file_index, text)]

    resizing_files = {
        file_index
        for file_index, records in patches_by_file.items()
        if any(len(patch[2]) != patch[1] for patch, _ in records)
    }
    fallback_reasons = {}
    verification_results = {}
    relocations_by_file = {}

    while True:
        discovery_failures = {}
        relocations_by_file = {}
        for file_index in sorted(resizing_files):
            try:
                relocations_by_file[file_index] = discover_relocations(
                    data,
                    file_patches(file_index),
                    entries=entries,
                    segments=segments,
                    lengths=lengths,
                )
            except ValueError as exc:
                discovery_failures[file_index] = str(exc)
        if discovery_failures:
            fallback_reasons.update(discovery_failures)
            resizing_files.difference_update(discovery_failures)
            continue

        final_patches, applied_ids = [], set()
        for file_index in patches_by_file:
            if file_index in resizing_files:
                final_patches += file_patches(file_index)
                applied_ids.update(i for _, i in patches_by_file[file_index] if i)
                continue
            # in-place: a passage (one text box) is all English or all Japanese, never mixed
            for group in passage_groups(data, all_occ[file_index], lengths):
                if any(missing for _, _, _, _, missing in group) or any(
                    new is not None and len(new) > old_len for _, old_len, new, _, _ in group
                ):
                    skipped["passage kept Japanese (in-place fallback)"] += sum(
                        new is not None for _, _, new, _, _ in group
                    )
                    continue
                for off, old_len, new, i, _ in group:
                    if new is None:
                        continue
                    final_patches.append((off, old_len, new[:-1] + b" " * (old_len - len(new)) + b"\x00"))
                    if i:
                        applied_ids.add(i)

        relocations = [
            relocation
            for file_relocations in relocations_by_file.values()
            for relocation in file_relocations
        ]
        out = apply_patches(data, final_patches, relocations)
        verification_failures = {}
        verification_results = {}
        for file_index in sorted(resizing_files):
            try:
                verification_results[file_index] = verify_resized_subfile(
                    data,
                    out,
                    file_index,
                    file_patches(file_index),
                    relocations,
                    segments=segments,
                    lengths=lengths,
                )
            except ValueError as exc:
                verification_failures[file_index] = str(exc)
        if verification_failures:
            fallback_reasons.update(verification_failures)
            resizing_files.difference_update(verification_failures)
            continue
        break

    new_entries = parse_index(out)
    assert all(o % ALIGN == 0 and s % ALIGN == 0 for o, s, _ in new_entries), "archive lost 16-byte alignment"
    assert new_entries[-1][0] + new_entries[-1][1] == len(out), "archive entries not contiguous"
    applied_rows = [report_rows[i] for i in report_rows if i in applied_ids]
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    open(dst, "wb").write(compress(out))
    with open(path_of("patch_report.tsv"), "w", encoding="utf-8", newline="") as f:
        f.write("id\tlines\tchars\ttext\n")
        for i, n, c, t in applied_rows:
            f.write(f"{i}\t{n}\t{c}\t{t.replace('%N', ' | ')}\n")
    with open(path_of("subfile_build_status.tsv"), "w", encoding="utf-8", newline="") as f:
        f.write("subfile\tstatus\tinstructions\ttext_starts\trelocations\tdetail\n")
        for file_index in sorted(patches_by_file):
            if file_index in resizing_files:
                result = verification_results[file_index]
                status = "resized and verified"
                detail = ""
            elif file_index in fallback_reasons:
                status = "in-place fallback"
                result = {}
                detail = fallback_reasons[file_index]
            else:
                status = "in-place only"
                result = {}
                detail = "all selected replacements fit their original byte lengths"
            f.write(
                f"{file_index}\t{status}\t{result.get('instructions', '')}\t"
                f"{result.get('text_starts', '')}\t{result.get('relocations', '')}\t"
                f"{detail}\n"
            )
    over = sum(1 for _, n, _, _ in applied_rows if n > 4)
    with open(path_of("too_long_lines.tsv"), "w", encoding="utf-8", newline="") as f:
        f.write("id\trows\tchars\ttext (shorten these: more than 4 rows do not fit the box)\n")
        for i, n, c, t in applied_rows:
            if n > 4 and i not in centered_ids:
                f.write(f"{i}\t{n}\t{c}\t{t.replace('%N', ' | ')}\n")
    text_patches = sum(1 for _, _, new in final_patches if new.strip(b"\x00"))
    print(f"patched {text_patches} string occurrences from {len(applied_ids)} lines; skipped {skipped}")
    print(f"speaker names patched: {name_count}; names missing from the glossary: {dict(unknown_names)}")
    print(f"centered-page strings: {sum(1 for o in centered)}")
    print(f"relocated {len(relocations)} bytecode pointers")
    print(f"resized and verified sub-files: {len(resizing_files)}")
    print(f"in-place fallback sub-files: {sorted(fallback_reasons)}")
    print(f"uncompressed {len(data)} -> {len(out)} bytes ({len(out) - len(data):+d}); lines needing more than 4 rows: {over} (see reports/too_long_lines.tsv)")
    print(f"wrote {dst}, reports/patch_report.tsv, and reports/subfile_build_status.tsv")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst"); ap.add_argument("--width", type=int, default=50)
    ap.add_argument("--subfile", type=int, action="append",
                    help="limit patching to this sub-file (repeatable; useful for safe test builds)")
    ap.add_argument("--extra-edits", help="extra id<TAB>english file applied last (for test builds)")
    a = ap.parse_args()
    main(a.src, a.dst, a.width, a.subfile, a.extra_edits)

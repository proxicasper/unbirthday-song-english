#!/usr/bin/env python3
"""Find a line you saw in the game (or in Luna's text window) in the translation files.

    python find_line.py "私は死神特殊機関O3BRの長を務めるアイラ。"   show the matching line(s) + 2 lines before/after
    python find_line.py --file seen.txt                           check many lines (one pasted line per row of seen.txt)
    python find_line.py --table                                   write review_table.tsv: scene, id, speaker, Japanese, English

WHY IT IS NEEDED: translations.tsv only holds  id <tab> english , no Japanese, and Luna changes the text it shows you
(full-width letters/digits become normal ones: Ｏ３ＢＲ -> O3BR, ４ -> 4; '……' becomes '...'; line breaks vanish).
A plain search for the text you copied from Luna therefore often fails even though the line is there. This tool
normalises both sides first. English comes from polished.tsv when a line is polished, else from translations.tsv.
Reads: translation_input.tsv, occurrences.json, translations.tsv, polished.tsv (optional).
"""
from paths import path_of
import argparse, csv, json, os, re, sys, unicodedata


def norm(s):
    s = unicodedata.normalize("NFKC", s.replace("%N", ""))          # NFKC: full-width -> normal, '…' -> '...'
    s = re.sub(r"\.{2,}", "…", s)                                   # any run of dots -> one ellipsis
    return re.sub(r"[\s　「」『』（）()“”\"'’‘]", "", s)


def rd(p):
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def load():
    inp = [(r[0], r[1], r[2]) for r in rd(path_of("translation_input.tsv"))[1:] if len(r) >= 3]
    occ = json.load(open(path_of("occurrences.json"), encoding="utf-8")) if os.path.exists(path_of("occurrences.json")) else {}
    en = {r[0]: r[1] for r in rd(path_of("translations.tsv")) if len(r) >= 2} if os.path.exists(path_of("translations.tsv")) else {}
    if os.path.exists(path_of("polished.tsv")):
        en.update({r[0]: r[1] for r in rd(path_of("polished.tsv")) if len(r) >= 2})
    rows = []
    for i, sp, jp in inp:
        at = occ.get(i, {}).get("at", [[None, 0]])[0]
        rows.append(dict(id=i, scene=at[0], off=at[1], speaker=sp, jp=jp, en=en.get(i, "(NO TRANSLATION YET)"), n=norm(jp)))
    return rows


def show(rows, k, width=0):
    r = rows[k]
    print(f"  {r['id']}  scene {r['scene']}  [{r['speaker'] or 'narration'}]")
    print(f"      JP: {r['jp'].replace('%N', ' | ')}")
    print(f"      EN: {r['en'].replace('%N', ' | ')}")


def search(rows, q):
    nq = norm(q)
    hits = [k for k, r in enumerate(rows) if nq and (nq in r["n"] or (len(r["n"]) >= 6 and r["n"] in nq))]
    if hits:
        return hits, "exact"
    # fallback for text that merges several lines (Luna sometimes shows a whole scene at once)
    wins = {nq[i:i + 10] for i in range(0, max(len(nq) - 9, 0), 3)}
    score = {}
    for k, r in enumerate(rows):
        c = sum(1 for w in wins if w in r["n"])
        if c:
            score[k] = c
    return sorted(score, key=score.get, reverse=True)[:6], "partial"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("--file")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()
    rows = load()
    if a.table:
        with open(path_of("review_table.tsv"), "w", encoding="utf-8", newline="") as f:
            f.write("scene\tid\tspeaker\tjapanese\tenglish\n")
            for r in rows:
                f.write(f"{r['scene']}\t{r['id']}\t{r['speaker']}\t{r['jp']}\t{r['en']}\n".replace("%N", " "))
        print(f"wrote review_table.tsv ({len(rows)} lines)")
        return
    queries = [ln.strip() for ln in open(a.file, encoding="utf-8")] if a.file else [a.text or ""]
    queries = [q for q in queries if q]
    if not queries:
        sys.exit('usage: python find_line.py "japanese text"   |   --file seen.txt   |   --table')
    missing = 0
    for q in queries:
        hits, kind = search(rows, q)
        print(f"\n> {q[:70]}")
        if not hits:
            missing += 1
            print("  NOT FOUND in the translation input (this one really is missing; please tell me the exact text)")
            continue
        if kind == "partial":
            print("  no single line matches; these lines share text with it:")
        for k in hits[: (1 if kind == "exact" and a.file else 3)]:
            if not a.file:
                for j in range(max(0, k - 2), k):
                    show(rows, j)
                print("  ---- match ----")
            show(rows, k)
            if not a.file:
                for j in range(k + 1, min(len(rows), k + 3)):
                    show(rows, j)
    if a.file:
        print(f"\n{len(queries) - missing} of {len(queries)} lines found, {missing} not found")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check EVERY line of the current translation against your rules, in code. No API, no cost.

    python audit.py

Checks translations/english.tsv (the final English of every line).
Writes: audit.tsv       id, problem, japanese, english   (every remaining rule problem)
        audit_ids.txt   the ids with problems, for:  python polish.py --ids-file audit_ids.txt --redo
Prints how many lines have no translation and which rule problems are most common.
Needs polish.py in the same folder (it provides the checks). Checks are heuristics: skim a few before trusting them.
"""
from paths import path_of
import collections, os, re

import polish as P


def main():
    inp = [(r[0], r[1], r[2]) for r in P.load_tsv(path_of("translation_input.tsv"))[1:] if len(r) >= 3]
    draft = {}
    pol = {r[0]: r[1] for r in P.load_tsv(path_of("english.tsv")) if len(r) >= 2}
    gloss = {}
    if os.path.exists(path_of("names_glossary.tsv")):
        for r in P.load_tsv(path_of("names_glossary.tsv"))[1:]:
            if len(r) >= 3 and r[1].strip():
                gloss[r[1].strip()] = r[2].strip()
    names = {jp: gloss[jp] for jp in P.CHECK_NAMES if gloss.get(jp)}
    kinds, bad_ids, missing, unpolished = collections.Counter(), [], 0, 0
    with open(path_of("audit.tsv"), "w", encoding="utf-8", newline="") as f:
        for i, sp, jp in inp:
            en = pol.get(i)
            if en is None:
                en = draft.get(i)
                unpolished += 1
            if en is None:
                missing += 1
                f.write(f"{i}\tNO TRANSLATION YET\t{jp}\t\n")
                bad_ids.append(i)
                continue
            plain = P.jp_plain(jp)
            hard, soft = P.check(plain, P.collapse(P.clean(en)), names)
            hard = [h for h in hard if h != "contains %N"]          # %N in the draft is expected until lines are re-wrapped
            for p in hard + soft:
                kinds[re.sub(r"'[^']*'|\\S*[ぁ-んァ-ヶ一-龯]\\S*", "..", p)[:60]] += 1
                f.write(f"{i}\t{p}\t{jp}\t{en}\n")
            if hard or soft:
                bad_ids.append(i)
    open(path_of("audit_ids.txt"), "w", encoding="utf-8").write("\n".join(dict.fromkeys(bad_ids)) + "\n")
    print(f"{len(inp)} lines: {len(pol)} translated, {missing} with no translation at all")
    print(f"{len(set(bad_ids))} lines have at least one remaining problem (see audit.tsv)")
    for k, v in kinds.most_common(8):
        print(f"  {v:5d}  {k}")


if __name__ == "__main__":
    main()

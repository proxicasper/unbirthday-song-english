#!/usr/bin/env python3
"""Fill the EMPTY english cells in names_glossary.tsv using Gemini, once, before the big translation run.

    python fill_names.py            # fills blanks, keeps everything you already typed
    python fill_names.py --dry-run  # show the suggestions without saving

Uses the same MODEL and GEMINI_API_KEY as translate.py. A backup is saved as names_glossary.tsv.bak.
Review the result afterwards: kanji names have ambiguous readings and the model can only guess.
"""
from paths import path_of
import argparse, csv, json, os, shutil, sys, time

import translate as T   # reuses MODEL and the TSV helpers

PROMPT = """You are helping translate a Japanese otome visual novel (modern Japan plus the afterlife; shinigami characters) into English.
For each Japanese name or speaker label below, give the English rendering to use in the script.

Rules:
- Proper names: standard Hepburn romanization, given name only unless a full name is shown, family-name-first only if the text shows a full name. No macrons (write Ryuu as Ryu, Shuuji as Shuji).
- Descriptive labels (e.g. 'Hotori's friend', 'male classmate', 'teacher'): a short natural English label in sentence case.
- '？？？' stays '???'.
- Names already filled in the glossary are fixed. Stay consistent with them (e.g. if ほとり is Hotori, then ほとりの母 is "Hotori's mother").
- If a kanji name has several plausible readings, choose the most likely from the sample lines and mention it in the "note" field. Otherwise leave "note" empty.
Return ONLY a JSON array: [{"id": "...", "english": "...", "note": "..."}] with exactly the ids given."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if T.MODEL.startswith("PUT-"):
        sys.exit("Set MODEL in translate.py first.")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("Set the GEMINI_API_KEY environment variable first.")
    from google import genai
    from google.genai import types
    client = genai.Client()

    rows = T.load_tsv(path_of("names_glossary.tsv"))
    header, body = rows[0], [r + [""] * (3 - len(r)) for r in rows[1:]]
    lines = [(r[1], r[2]) for r in T.load_tsv(path_of("translation_input.tsv"))[1:] if len(r) >= 3]
    fixed = {r[1]: r[2] for r in body if r[2].strip()}
    blanks = [r for r in body if not r[2].strip()]
    print(f"{len(fixed)} names already filled, {len(blanks)} to suggest")
    if not blanks:
        return

    def info(jp):
        spoken = [t for sp, t in lines if sp == jp]
        mentioned = [t for sp, t in lines if sp != jp and jp in t]
        return {"times_speaking": len(spoken),
                "sample_lines_they_speak": [s[:60] for s in spoken[:3]],
                "sample_lines_mentioning_them": [s[:60] for s in mentioned[:2]]}

    suggestions = {}
    for n in range(0, len(blanks), 30):
        chunk = blanks[n:n + 30]
        payload = {"already_fixed_glossary": fixed,
                   "names_to_fill": [{"id": r[0], "japanese": r[1], **info(r[1])} for r in chunk]}
        for attempt in range(6):
            try:
                resp = client.models.generate_content(
                    model=T.MODEL, contents=json.dumps(payload, ensure_ascii=False),
                    config=types.GenerateContentConfig(system_instruction=PROMPT,
                                                       response_mime_type="application/json", temperature=0.2))
                data = json.loads(resp.text)
                got = {str(d["id"]): (T.clean(d["english"]), T.clean(d.get("note", ""))) for d in data}
                if set(got) != {r[0] for r in chunk}:
                    raise ValueError("id mismatch")
                suggestions.update(got)
                break
            except Exception as e:
                wait = min(60, 5 * 2 ** attempt)
                print(f"  attempt {attempt + 1} failed: {e}\n  waiting {wait}s...", file=sys.stderr)
                time.sleep(wait)
        else:
            print(f"  gave up on {len(chunk)} names; fill those by hand", file=sys.stderr)

    for r in body:
        if r[0] in suggestions:
            en, note = suggestions[r[0]]
            print(f"{r[0]}  {r[1]}  ->  {en}" + (f"   [{note}]" if note else ""))
            if not args.dry_run:
                r[2] = en
    if not args.dry_run:
        shutil.copy(path_of("names_glossary.tsv"), path_of("names_glossary.tsv.bak"))
        with open(path_of("names_glossary.tsv"), "w", encoding="utf-8", newline="") as f:
            f.write("\t".join(header) + "\n")
            for r in body:
                f.write("\t".join(r[:3]) + "\n")
        print("saved names_glossary.tsv (backup: names_glossary.tsv.bak). Please review it.")

if __name__ == "__main__":
    main()

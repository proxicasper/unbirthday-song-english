#!/usr/bin/env python3
"""Batch-translate translation_input.tsv (id, speaker, japanese) with the DeepL API.

Only used to make the first machine draft. That draft has since been edited and merged into
translations/english.tsv, which is the file the build reads: edit that file, not this tool's output.

Setup:
    python3 -m venv venv && source venv/bin/activate
    pip install -U deepl
    export DEEPL_API_KEY="your key"   # Free keys end in :fx

Test:     python translate.py --limit 100
Full run: python translate.py         (re-run to resume)

Reads : translation_input.tsv, names_glossary.tsv (japanese -> english)
Writes: translations.tsv, review.tsv, failures.tsv
"""
from paths import path_of
import argparse, csv, os, sys, time

import deepl

# try:  # optional: enable if you use a .env file
#     from dotenv import load_dotenv; load_dotenv()
# except ImportError:
#     pass

# ---------------- settings ----------------
SOURCE_LANG   = "JA"
TARGET_LANG   = "EN-US"
GLOSSARY_LANG = "EN"        # DeepL glossaries want the language without region
BATCH_SIZE    = 50          # DeepL max 50 text items per request
PAUSE_SECONDS = 1.0
MAX_RETRIES   = 6
USE_GLOSSARY  = True

# %N is protected with a private-use unicode char, restored after translation.
NL_TOKEN = "\uE000"

# Term rules DeepL can enforce via glossary (edit freely).
EXTRA_GLOSSARY = {
    "死神":       "shinigami",
    "死の選択権": "Right to Choose Death",
    "ネバーワールド": "Never World",
}


def load_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def load_inputs():
    rows = load_tsv(path_of("translation_input.tsv"))[1:]
    lines = [(r[0], r[1], r[2]) for r in rows if len(r) >= 3]
    gloss = {}
    if os.path.exists(path_of("names_glossary.tsv")):
        for r in load_tsv(path_of("names_glossary.tsv"))[1:]:
            if len(r) >= 3 and r[1].strip():
                gloss[r[1].strip()] = r[2].strip()
    missing = [jp for jp, en in gloss.items() if not en]
    if missing:
        print(f"WARNING: {len(missing)} names have no English spelling yet "
              f"(e.g. {missing[:5]})", file=sys.stderr)
    return lines, gloss


def load_done():
    done = {}
    if os.path.exists(path_of("translations.tsv")):
        for r in load_tsv(path_of("translations.tsv")):
            if len(r) >= 2:
                done[r[0]] = r[1]
    return done


def clean(s):
    return " ".join(str(s).replace("\t", " ").splitlines()).strip()


def protect(t):
    return t.replace("%N", NL_TOKEN)


def unprotect(t):
    return t.replace(NL_TOKEN, "%N")


def build_glossary(translator, gloss):
    if not USE_GLOSSARY:
        return None
    entries = {**EXTRA_GLOSSARY, **{k: v for k, v in gloss.items() if v}}
    if not entries:
        return None
    # Reuse an existing glossary named "vn-terms" if present
    try:
        for g in translator.list_glossaries():
            if getattr(g, "name", "") == "vn-terms" and g.ready:
                print(f"Using existing glossary {g.glossary_id}", file=sys.stderr)
                return g
    except Exception as e:
        print(f"could not list glossaries: {e}", file=sys.stderr)
    try:
        g = translator.create_glossary(
            "vn-terms", SOURCE_LANG, GLOSSARY_LANG, entries=entries
        )
        print(f"Created glossary {g.glossary_id} ({len(entries)} entries)",
              file=sys.stderr)
        return g
    except Exception as e:
        print(f"could not create glossary: {e} (continuing without)", file=sys.stderr)
        return None


def translate_batch(translator, glossary, batch, failures):
    for attempt in range(MAX_RETRIES):
        try:
            texts = [protect(jp) for _, _, jp in batch]
            results = translator.translate_text(
                texts,
                source_lang=SOURCE_LANG,
                target_lang=TARGET_LANG,
                glossary=glossary,          # None is OK
                preserve_formatting=True,
            )
            if not isinstance(results, list):
                results = [results]
            if len(results) != len(batch):
                raise ValueError(f"got {len(results)} results for {len(batch)} inputs")
            return {batch[i][0]: unprotect(clean(r.text)) for i, r in enumerate(results)}
        except Exception as e:
            print(f"  attempt {attempt + 1} failed: {e}", file=sys.stderr)
            time.sleep(min(60, 5 * 2 ** attempt))
    if len(batch) == 1:
        failures.append(batch[0])
        return {}
    mid = len(batch) // 2
    print(f"  splitting batch of {len(batch)}", file=sys.stderr)
    out = translate_batch(translator, glossary, batch[:mid], failures)
    out.update(translate_batch(translator, glossary, batch[mid:], failures))
    return out


def main():
    global USE_GLOSSARY
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=BATCH_SIZE)
    ap.add_argument("--no-glossary", action="store_true")
    args = ap.parse_args()
    if args.no_glossary:
        USE_GLOSSARY = False

    key = os.environ.get("DEEPL_API_KEY")
    if not key:
        sys.exit("Set the DEEPL_API_KEY environment variable first.")
    server_url = "https://api-free.deepl.com" if key.endswith(":fx") else None
    translator = deepl.DeepLClient(key, server_url=server_url) if server_url else deepl.DeepLClient(key)

    lines, gloss = load_inputs()
    if args.limit:
        lines = lines[:args.limit]
    info = {i: (sp, jp) for i, sp, jp in lines}
    done = load_done()
    todo = [l for l in lines if l[0] not in done]
    print(f"{len(done)} already done, {len(todo)} to go")

    glossary = build_glossary(translator, gloss) if USE_GLOSSARY else None

    out   = open(path_of("translations.tsv"), "a", encoding="utf-8", newline="")
    review = open(path_of("review.tsv"),       "a", encoding="utf-8", newline="")
    fail_f = open(path_of("failures.tsv"),     "a", encoding="utf-8", newline="")

    for n in range(0, len(todo), args.batch):
        batch = todo[n:n + args.batch]
        print(f"batch {n // args.batch + 1}: {batch[0][0]} .. {batch[-1][0]}")
        failures = []
        got = translate_batch(translator, glossary, batch, failures)
        for i, sp, jp in batch:
            if i not in got:
                continue
            en = got[i]
            out.write(f"{i}\t{en}\n")
            if jp.count("%N") != en.count("%N"):
                review.write(f"{i}\t%N count differs\t{jp}\t{en}\n")
            if not en:
                review.write(f"{i}\tempty\t{jp}\t\n")
            if "死の選択権" in jp and "Right to Choose Death" not in en:
                review.write(f"{i}\tterm rule\t{jp}\t{en}\n")
            if "死神" in jp and "shinigami" not in en.lower():
                review.write(f"{i}\tshinigami term?\t{jp}\t{en}\n")
            done[i] = en
        for i, sp, jp in failures:
            fail_f.write(f"{i}\t{sp}\t{jp}\n")
        for f in (out, review, fail_f):
            f.flush()
        time.sleep(PAUSE_SECONDS)

    print("finished. Check review.tsv and failures.tsv.")


if __name__ == "__main__":
    main()
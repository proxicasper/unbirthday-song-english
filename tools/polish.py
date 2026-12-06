#!/usr/bin/env python3
"""Polish the DeepL draft with an LLM through OpenRouter, cross-checking EVERY line against the original Japanese.

Only used for the first polishing pass. Its output was merged into translations/english.tsv, which is the
file the build reads: edit that file, not this tool's output.

For each line the model sees: speaker, the ORIGINAL Japanese (source of truth), and the DeepL draft.
After the model answers, this script CHECKS the result against your rules in code (not just in the prompt),
re-asks the model about lines that break a rule, and logs anything still wrong for you to review.

Setup:   source venv/bin/activate ; pip install -U openai ; export OPENROUTER_API_KEY="..."
Model:   export POLISH_MODEL="provider/model-name:free"   (pick a model ending in :free on openrouter.ai/models)
Backup:  export POLISH_FALLBACK="other/model:free,another/model:free"   (optional; tried when the first one is busy)

USING GOOGLE GEMINI (paid key) THROUGH THIS SCRIPT - Gemini has an OpenAI-compatible endpoint:
  export POLISH_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
  export POLISH_API_KEY="your Gemini key"          export POLISH_MODEL="the Gemini model id you used before"
  add  --reasoning low  to limit the model's hidden "thinking" (thinking tokens are billed as output tokens)
Redo specific lines:  python polish.py --ids-file audit_ids.txt --redo      (see audit.py)

FREE-TIER NOTES (OpenRouter ':free' models, as published late 2026 - check openrouter.ai for current numbers):
  * 20 requests/minute, and 50 requests/DAY (1,000/day once the account has bought $10 of credits; counted per day, UTC)
  * failed attempts also count, so this script retries very little and stops cleanly when a limit is hit
  * the script uses 1 request per batch, plus 1 more when some lines in the batch need a second try
  * --only-risky covers about 1,050 lines (~18 batches of 60): small enough for one free day
  * a full pass is ~290 batches (~500 requests with second tries): needs the 1,000/day tier, or about 10 days at 50/day
  * progress is saved after every batch: just run the same command again later
  * free models may log or train on prompts; add --deny-training to skip providers that do
Test:    python polish.py --limit 100          (about 2-4 requests)
Cheaper: python polish.py --only-risky      (only lines touching your rules / Zen's swagger words)
Cap:     python polish.py --max-requests 40     (stop before using more than 40 requests this run)
Full:    python polish.py                   (re-run to resume)

Reads : translation_input.tsv (id, speaker, japanese), translations.tsv (the DeepL draft), names_glossary.tsv
Writes: polished.tsv          id <tab> english   (final text; NO %N - a later tool re-wraps lines)
        polish_changes.tsv    id, japanese, draft, polished   (only lines that changed - skim this!)
        polish_review.tsv     id, issue, japanese, polished   (rule problems or model doubts to look at)
        polish_failures.tsv   lines the model never returned
"""
from paths import path_of
import argparse, csv, json, os, re, sys, time

TOKENS = {"in": 0, "out": 0}      # running token count, printed after every batch
STATE = {"reqs": 0, "max": 0, "deny_training": False, "mi": 0, "reasoning": None}


class StopRun(Exception):
    """Raised to stop cleanly (daily limit, money problem, service down). Progress is already saved."""

MODEL = os.environ.get("POLISH_MODEL", "PUT-A-MODEL-ID-HERE")
MODELS = [MODEL] + [m.strip() for m in os.environ.get("POLISH_FALLBACK", "").split(",") if m.strip()]


def current_model():
    return MODELS[STATE["mi"] % len(MODELS)]
BATCH_SIZE = 60
CONTEXT_LINES = 4
PAUSE_SECONDS = 1.0
MAX_RETRIES = 2            # free tiers count failed attempts: keep this low
HONORIFICS = "keep"     # "keep" or "drop"

TERM_RULES = """\
- 死の選択権 is ALWAYS translated exactly as "Right to Choose Death" (also inside 『』 quote marks).
- 死神 (shinigami) is ALWAYS the romanized word "shinigami" (never "reaper", "grim reaper", or "death god"). \
Lowercase unless it starts a sentence; the plural is also "shinigami".
- O3BR stays "O3BR" in capitals. ネバーワールド is "Never World".
- Family terms: when characters call each other brother, sister, big brother, little sister, etc., ALWAYS keep that \
word in the English (e.g. お兄ちゃん -> "big brother" or "Big Brother Name"), even if they are not blood relatives, \
whenever they habitually address each other that way. Omit it only when someone casually addresses a stranger or non-relative.
- Use the glossary spellings for every name."""

STORY_CONTEXT = """\
Modern-day Japan plus the Underworld. Hotori (female) learns from two shinigami, Zen and Rikka, that she has 30 days to \
live; they help her confess to her crush Shizuru before then. Tone: comic school and slice-of-life banter mixed with \
bittersweet drama about mortality and regret. Keep banter punchy and dramatic scenes sincere.
Japanese often omits pronouns; infer them from this list:
- Hotori: female protagonist. Gentle, earnest, timid; polite with strangers and Shizuru, candid or flustered with Zen and Rikka.
- Zen: male. Loud, arrogant, smug, blunt, teasing; rough speech (ore/omae, オレ様 = "the great me"); never overly polite.
- Rikka: male. Stoic, deadpan, dry; short, flat, matter-of-fact lines.
- Shizuru: male. Warm, charming, gentlemanly class president; sincere; says boku.
- Aira: female. Looks young but is old and senior; formal, dignified section chief of O3BR.
- Sora: male. Elusive and guarded with shinigami; gentle and protective with Hotori.
(Add other frequent speakers here, e.g. セイ, アンリ, シュウジ, 空人, with gender and role.)"""

# Japanese names whose English spelling is verified in code (spelling taken from names_glossary.tsv).
CHECK_NAMES = ["ゼン", "リッカ", "静流", "ソラ", "アイラ", "ほとり", "灯里", "空人", "神乃", "カミノ",
               "セイ", "アンリ", "シュウジ", "ほなみ", "アキ", "立華", "立歌"]

SYSTEM = """You are the final editor of the English script of a Japanese visual novel (otome game).
For every line you receive the speaker, the ORIGINAL Japanese ("japanese", the source of truth) and a machine-translated \
"draft" that was produced WITHOUT any context. Produce the final English line.

Method: compare the draft with the Japanese clause by clause.
- Fix mistranslations, missing or invented content, wrong pronouns/gender (Japanese often drops pronouns; infer from the \
speaker, the previous lines and the character notes), and flat or wrong voice.
- Restore anything the draft dropped, above all family terms and honorifics (see rules).
- Make each speaker sound like themselves.
- If the draft is already accurate and natural, keep it as is. Edit only what needs editing.
- Translate faithfully. Do not soften, censor, summarize or add content.
- Honorifics: {honorifics}.

Output: ONLY a JSON object {{"lines": [{{"id": "...", "english": "...", "note": "..."}}, ...]}}, one entry per input line, same ids, same order. No text outside the JSON.
"english" is ONE line of text: no line breaks and no "%N" (a separate tool re-wraps lines later). Spoken lines in 「」 become \
normal English quotation marks; thoughts in （） stay in parentheses.
"note" is empty unless the line is genuinely ambiguous; then one short sentence saying what is unclear.
If an input item has a "problem" field, your previous answer broke a rule: fix exactly that.

Mandatory rules:
{terms}

Story context:
{context}
"""

FAMILY_JP = re.compile(r"(?:お?兄|お?姉|妹|弟(?!子))")
FAMILY_EN = re.compile(r"\b(?:brother|brothers|sister|sisters|bro|sis|sibling|siblings)\b", re.I)
SUFFIX_MAP = {"さん": "san", "君": "kun", "くん": "kun", "様": "sama", "さま": "sama", "ちゃん": "chan", "先輩": "senpai"}
RISKY = re.compile(r"死神|死の選択権|ネバーワールド|オレ様|俺様|貴様|お前|てめ|" + FAMILY_JP.pattern)


def load_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def clean(s):
    return " ".join(str(s).replace("\t", " ").replace("%N", " ").splitlines()).strip()


def collapse(s):
    return re.sub(r"\s{2,}", " ", s).strip()


def jp_plain(s):
    return s.replace("%N", "")


def check(jp, en, names):
    """Return (hard_problems, soft_problems) for one finished line."""
    hard, soft = [], []
    if not en.strip():
        hard.append("empty")
    if "%N" in en:
        hard.append("contains %N")
    if "死の選択権" in jp and "Right to Choose Death" not in en:
        hard.append('死の選択権 must be "Right to Choose Death"')
    if "死神" in jp and "shinigami" not in en.lower():
        hard.append('死神 must be "shinigami"')
    if re.search(r"reaper|death god|god of death", en, re.I):
        hard.append('never "reaper" / "death god": use "shinigami"')
    if "ネバーワールド" in jp and "Never World" not in en:
        hard.append('ネバーワールド must be "Never World"')
    if FAMILY_JP.search(jp) and not FAMILY_EN.search(en):
        soft.append("family term (brother/sister...) seems to be missing; include it if it is a habitual or family address")
    for jpn, eng in names.items():
        if jpn in jp and eng and not re.search(r"(?<![A-Za-z])" + re.escape(eng), en):
            soft.append(f"name {jpn} should appear as '{eng}'")
    if HONORIFICS == "keep":
        pat = "(?:" + "|".join(map(re.escape, names)) + ")(" + "|".join(map(re.escape, SUFFIX_MAP)) + ")"
        for m in re.finditer(pat, jp):
            if "-" + SUFFIX_MAP[m.group(1)] not in en.lower():
                soft.append(f"honorific {m.group(0)} should keep '-{SUFFIX_MAP[m.group(1)]}'")
                break
    return hard, soft


def auto_fix(en):
    en = re.sub(r"\b[Gg]rim [Rr]eapers?\b", "shinigami", en)
    en = re.sub(r"\b[Rr]eapers?\b", "shinigami", en)
    en = en.replace("%N", " ")
    return collapse(en)


def build_system(gloss):
    g = "\n".join(f"{jp} = {en}" for jp, en in gloss.items() if en)
    return SYSTEM.format(
        honorifics=("keep Japanese honorifics such as -san, -sama, -kun, -chan" if HONORIFICS == "keep"
                    else "drop honorifics and use natural English address"),
        terms=TERM_RULES + ("\n\nName glossary (always use these exact spellings):\n" + g if g else ""),
        context=STORY_CONTEXT)


def ask(client, system, items, recent, gloss):
    def spk(s):
        return f"{s} ({gloss[s]})" if s and gloss.get(s) else s
    payload = {"previous_final_lines_for_context": recent,
               "lines": [dict(id=i["id"], speaker=spk(i["speaker"]), japanese=i["japanese"], draft=i["draft"],
                              **({"problem": i["problem"], "your_previous_answer": i["prev"]} if i.get("problem") else {}))
                         for i in items]}
    if STATE["max"] and STATE["reqs"] >= STATE["max"]:
        raise StopRun(f"reached --max-requests ({STATE['max']})")
    STATE["reqs"] += 1
    extra = {"extra_body": {"provider": {"data_collection": "deny"}}} if STATE["deny_training"] else {}
    if STATE["reasoning"]:
        extra["reasoning_effort"] = STATE["reasoning"]
    resp = client.chat.completions.create(
        model=current_model(), temperature=0.3, max_tokens=8000,
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}], **extra)
    if getattr(resp, "usage", None):
        TOKENS["in"] += resp.usage.prompt_tokens or 0
        TOKENS["out"] += resp.usage.completion_tokens or 0
    text = resp.choices[0].message.content if resp.choices else None
    if not text:
        raise ValueError("empty or refused response")
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("lines") or next(iter(data.values()))
    got = {str(d["id"]): (clean(d["english"]), clean(d.get("note", "") or "")) for d in data}
    if set(got) != {i["id"] for i in items}:
        raise ValueError(f"id mismatch: missing {len({i['id'] for i in items} - set(got))}")
    return got


def classify(e):
    msg = str(e).lower()
    code = getattr(e, "status_code", None)
    if code == 402 or ("credit" in msg and ("insufficient" in msg or "negative" in msg)):
        return "money"
    if code == 429 or "rate limit" in msg or "rate-limit" in msg or "429" in msg:
        return "daily" if ("per-day" in msg or "per day" in msg or "daily" in msg) else "minute"
    if isinstance(e, (ValueError, KeyError, TypeError, AttributeError)):   # bad/empty/refused answer
        return "content"
    return "server"


def ask_robust(client, system, items, recent, gloss, failures):
    last_kind = None
    for attempt in range(MAX_RETRIES):
        try:
            return ask(client, system, items, recent, gloss)
        except StopRun:
            raise
        except Exception as e:
            last_kind = classify(e)
            detail = getattr(e, "body", None)
            print(f"  attempt {attempt + 1} on {current_model()} failed ({last_kind}): {str(e)[:200]}", file=sys.stderr)
            if detail:
                print(f"  provider said: {str(detail)[:500]}", file=sys.stderr)
            if last_kind == "daily":
                raise StopRun("Daily free-request limit reached. Run the same command again after midnight UTC.")
            if last_kind == "money":
                raise StopRun("OpenRouter reports a credit/payment problem. Check your account, then run again.")
            if last_kind in ("minute", "server") and len(MODELS) > 1:
                STATE["mi"] += 1                      # busy upstream: try the next model right away
                print(f"  switching to {current_model()}", file=sys.stderr)
            elif last_kind == "minute":
                print("  waiting 65 seconds (please do not press Ctrl+C)...", file=sys.stderr)
                time.sleep(65)
            elif last_kind == "server":
                time.sleep(min(60, 10 * 2 ** attempt))
    if last_kind != "content":
        raise StopRun("The service kept failing (it may be busy). Progress is saved; try again later.")
    if len(items) == 1:
        failures.append(items[0])
        return {}
    mid = len(items) // 2
    print(f"  splitting batch of {len(items)}", file=sys.stderr)
    out = ask_robust(client, system, items[:mid], recent, gloss, failures)
    out.update(ask_robust(client, system, items[mid:], recent, gloss, failures))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=BATCH_SIZE)
    ap.add_argument("--max-batches", type=int, default=0, help="stop after N batches (spending cap)")
    ap.add_argument("--max-requests", type=int, default=0, help="stop before using more than N API requests this run")
    ap.add_argument("--deny-training", action="store_true", help="OpenRouter: only use providers that do not train on prompts")
    ap.add_argument("--reasoning", choices=["minimal", "low", "medium", "high"], help="limit the model's thinking (cheaper); not every model supports every level")
    ap.add_argument("--ids-file", help="only polish the ids listed in this file (first column of each line)")
    ap.add_argument("--redo", action="store_true", help="with --ids-file: polish those ids again even if already polished")
    ap.add_argument("--only-risky", action="store_true", help="only lines that touch your rules or Zen's swagger words")
    args = ap.parse_args()
    if MODEL.startswith("PUT-"):
        sys.exit('Set the model first:  export POLISH_MODEL="model-id"')
    key = os.environ.get("POLISH_API_KEY") or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("Set POLISH_API_KEY (or OPENROUTER_API_KEY) first.")
    base_url = os.environ.get("POLISH_BASE_URL", "https://openrouter.ai/api/v1")   # other OpenAI-compatible services work too
    STATE["max"], STATE["deny_training"], STATE["reasoning"] = args.max_requests, args.deny_training, args.reasoning
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=key, max_retries=0)

    inp = [(r[0], r[1], r[2]) for r in load_tsv(path_of("translation_input.tsv"))[1:] if len(r) >= 3]
    draft = {r[0]: r[1] for r in load_tsv(path_of("translations.tsv")) if len(r) >= 2}
    gloss = {}
    if os.path.exists(path_of("names_glossary.tsv")):
        for r in load_tsv(path_of("names_glossary.tsv"))[1:]:
            if len(r) >= 3 and r[1].strip():
                gloss[r[1].strip()] = r[2].strip()
    names = {jp: gloss[jp] for jp in CHECK_NAMES if gloss.get(jp)}
    done = {r[0]: r[1] for r in load_tsv(path_of("polished.tsv")) if len(r) >= 2} if os.path.exists(path_of("polished.tsv")) else {}

    lines = inp[:args.limit] if args.limit else inp
    only_ids = None
    if args.ids_file:
        only_ids = {ln.split("\t")[0].strip() for ln in open(args.ids_file, encoding="utf-8") if ln.strip()}
    todo = []
    for i, sp, jp in lines:
        if only_ids is not None and i not in only_ids:
            continue
        if (i in done and not (only_ids is not None and args.redo)) or i not in draft:
            continue
        if args.only_risky and not RISKY.search(jp):
            continue
        todo.append(dict(id=i, speaker=sp, japanese=jp_plain(jp), draft=collapse(clean(draft[i]))))
    nb = -(-len(todo) // args.batch)
    print(f"{len(done)} already polished, {len(todo)} to do = {nb} batches = about {nb}-{2 * nb} requests")
    if any(not m.endswith(":free") for m in MODELS) and "openrouter" in base_url:
        print("NOTE: a model id here does not end in ':free', so it may cost credits.", file=sys.stderr)
    print("models:", ", ".join(MODELS))
    system = build_system(gloss)

    out = open(path_of("polished.tsv"), "a", encoding="utf-8", newline="")
    chg = open(path_of("polish_changes.tsv"), "a", encoding="utf-8", newline="")
    rev = open(path_of("polish_review.tsv"), "a", encoding="utf-8", newline="")
    fail = open(path_of("polish_failures.tsv"), "a", encoding="utf-8", newline="")
    recent = []
    for n in range(0, len(todo), args.batch):
        batch = todo[n:n + args.batch]
        if args.max_batches and n // args.batch >= args.max_batches:
            print("reached --max-batches; run again to continue")
            break
        print(f"batch {n // args.batch + 1}: {batch[0]['id']} .. {batch[-1]['id']}")
        failures = []
        try:
            got = ask_robust(client, system, batch, recent, gloss, failures)
        except StopRun as e:
            print(f"STOPPED: {e}")
            break
        stop = None
        # --- cross-check every answer against the Japanese and the rules, re-ask once if broken ---
        bad = []
        for it in batch:
            if it["id"] in got:
                en = got[it["id"]][0]
                hard, soft = check(it["japanese"], en, names)
                if hard or soft:
                    bad.append(dict(it, problem="; ".join(hard + soft), prev=en))
        if bad:
            print(f"  re-asking {len(bad)} line(s) that broke a rule")
            try:
                again = ask_robust(client, system, bad, recent, gloss, [])
            except StopRun as e:
                stop, again = str(e), {}
            for it in bad:
                if it["id"] in again:
                    got[it["id"]] = again[it["id"]]
        for it in batch:
            i = it["id"]
            if i not in got:
                continue
            en, note = got[i]
            hard, soft = check(it["japanese"], en, names)
            if hard:
                en = auto_fix(en)                       # deterministic fallback for hard rules
                hard, soft2 = check(it["japanese"], en, names)
                soft = soft2 if soft2 else soft
            out.write(f"{i}\t{en}\n")
            if en != it["draft"]:
                chg.write(f"{i}\t{it['japanese']}\t{it['draft']}\t{en}\n")
            for p in hard + soft:
                rev.write(f"{i}\t{p}\t{it['japanese']}\t{en}\n")
            if note:
                rev.write(f"{i}\tmodel note: {note}\t{it['japanese']}\t{en}\n")
            done[i] = en
        for it in failures:
            fail.write(f"{it['id']}\t{it['speaker']}\t{it['japanese']}\n")
        for f in (out, chg, rev, fail):
            f.flush()
        recent = [{"speaker": it["speaker"], "japanese": it["japanese"], "english": done[it["id"]]}
                  for it in batch[-CONTEXT_LINES:] if it["id"] in done]
        print(f"  requests this run: {STATE['reqs']} | tokens so far: {TOKENS['in']:,} in / {TOKENS['out']:,} out")
        if stop:
            print(f"STOPPED: {stop}")
            break
        time.sleep(PAUSE_SECONDS)
    print(f"done for now: {len(done)} lines polished. Skim polish_changes.tsv, then check polish_review.tsv and polish_failures.tsv.")


if __name__ == "__main__":
    main()

# Contributing

Help polishing the English is very welcome. The script started as a machine translation, so many lines can read more naturally.

## Where the text is
- `translations/polished.tsv`: the main English text. **Edit this file.**
- `translations/translations.tsv`: the original machine-translation draft (used only for lines missing from `polished.tsv`).
- `translations/my_edits.tsv`: shortened versions of 9 lines that were too long to fit in the text box (4 rows).
  These replace the same IDs in `polished.tsv`, so to change one of those 9 lines, edit it here.
- `translations/ui_translations.tsv`: menu/system text (English must stay short enough to fit; the build tells you).
- `data/names_glossary.tsv`: character name spellings (4th column = shorter form for the name box, max 18 characters).

Each line is `ID<TAB>English`. Keep the ID and the tab exactly as they are, one line per row.

## Style rules
- Keep honorifics (-san, -sama, -kun) and family terms as used in the original.
- 死神 = "shinigami" (never "reaper"); 死の選択権 = "Right to Choose Death"; O3BR in capitals; "Never World".
- Hotori, the protagonist, is female. Zen: arrogant; Rikka: deadpan; Shizuru: gentle; Aira: dignified; Sora: guarded.
- Do not add line breaks yourself: the build tool wraps the text to fit the box (max 4 rows of 50 characters).
- Plain ASCII is safest; curly quotes and "..." are converted automatically.

## How to send changes
Everything happens on GitHub; you do not need to contact anyone privately.
- **Small fix or report:** open an issue with the line ID (or the text and a screenshot) and your suggestion.
- **Editing yourself:** open `translations/polished.tsv` on GitHub, click the pencil icon ("Edit this file"),
  make your changes and click "Propose changes". GitHub makes a copy (fork) for you and opens a pull request.
  Say which scene or lines you changed. The maintainer reviews it and merges it into the next release.
- Please keep each pull request to one scene or a small batch of lines, so it is easy to review.

The Japanese script is not included in this repository (it is the game's content). If you own the game, you can
extract it yourself with `tools/extract_script.py` from your own decrypted `sn.bin`.

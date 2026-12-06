# Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record: English patch

An unofficial English fan translation of the PS Vita visual novel **Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record** (PCSG00912), for the **Vita3K** emulator.
Not affiliated with the developer or publisher. You need your own copy of the game.

**Download the patch from [Releases](../../releases)**; installation steps are in the release's README.

## Requirements
The patch only works on this exact game file. Check before patching:
- Game: Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record, Japan, **PCSG00912, version 01.00** (no update installed)
- Installed in **Vita3K** (Vita3K decrypts the game on install; the patch is for that installed `sn.bin`)
- `ux0/app/PCSG00912/data/sn.bin`: **1,046,329 bytes**, MD5 **`edda392f46cccf2629568b39c0f2a886`**

If your `sn.bin` is different (another version, an update, or still encrypted), the patcher will refuse it or
produce a broken file. Please open an [issue](../../issues) with your file size and MD5 instead.
How to get the MD5: Linux `md5sum sn.bin`, Mac `md5 sn.bin`, Windows PowerShell `Get-FileHash sn.bin -Algorithm MD5`.

## What is translated
- The whole story script, choices and speaker names
- Config menu help texts ("Detail" box) and system messages
- Not translated: menu buttons and labels that are pictures

Tested only in Vita3K (no crashes in testing). Not tested on a real PS Vita.

## Reporting problems and helping
- **Found a bad line, a typo or a broken screen?** Open an [issue](../../issues): describe it, add a screenshot and the text.
- **Want to improve the English yourself?** See [CONTRIBUTING.md](CONTRIBUTING.md).

## For developers
This repository holds the tools and English text, not the game's files.
- `tools/`: script extraction, LZSS (de)compression, bytecode-aware repacker (`build_patch.py`), menu patch builder (`build_ui_patch.py`)
- `translations/`: English text (`translations.tsv`, `polished.tsv` override in that order; `my_edits.tsv` holds shortened versions of lines too long for the text box), `ui_translations.tsv`
- `data/names_glossary.tsv`: name spellings; `tests/`: `python3 -m unittest discover -s tests`

# Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record (PS Vita, PCSG00912): English fan translation

Unofficial fan translation for the **Vita3K** emulator. You need your own copy of the game, installed in Vita3K.
Only tested in Vita3K (Windows build). Not tested on a real PS Vita.

## Requirements
The patch only works on this exact game file. Check before patching:
- Game: Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record, Japan, **PCSG00912, version 01.00** (no update installed)
- Installed in **Vita3K** (Vita3K decrypts the game on install; the patch is for that installed `sn.bin`)
- `ux0/app/PCSG00912/data/sn.bin`: **1,046,329 bytes**, MD5 **`edda392f46cccf2629568b39c0f2a886`**

If your `sn.bin` is different (another version, an update, or still encrypted), the patcher will refuse it or
produce a broken file. Please open an issue with your file size and MD5 instead.
How to get the MD5: Linux `md5sum sn.bin`, Mac `md5 sn.bin`, Windows PowerShell `Get-FileHash sn.bin -Algorithm MD5`.

## What is translated
- The whole story script, choices and speaker names
- The Config menu help texts ("Detail" box) and system messages
- Not translated: menu buttons/labels that are pictures

## Files
- `sn_english.xdelta`: patch for the game's script file `sn.bin`
- `PCSG00912_ui_english.txt`: Vita3K patch for the menu/system text (optional)

## How to install
1. Find your Vita3K data folder (in Vita3K: **File > Open Pref Path**). The game is in
   `ux0/app/PCSG00912/data/sn.bin`. **Make a backup copy of `sn.bin` first.**
2. Check that it is the right file (see Requirements above).
3. Apply `sn_english.xdelta` to `sn.bin`:
   - Windows / Mac: use **Delta Patcher** (pick `sn.bin` as the original file and `sn_english.xdelta` as the patch).
   - Linux: `xdelta3 -d -s sn.bin sn_english.xdelta sn_new.bin`
4. Replace `sn.bin` with the patched file (name it `sn.bin`). Patched MD5: `1daec7aa53fdb7327396c01732e70d64`.
5. Optional, for the menu text: copy `PCSG00912_ui_english.txt` into Vita3K's `patch` folder
   (Windows: next to `Vita3K.exe`; Linux/Mac: the `patch` folder in Vita3K's data folder, create it if missing).
6. Start a **NEW GAME**. Old saves made with the Japanese script will not work correctly.

## Notes
- Names follow the translator's glossary (e.g. Hotori, Zen, Rikka, Shizuru, Sora, Aira); shinigami and honorifics are kept.
- Problems: open an issue with a screenshot and the line of text.

# Un:BIRTHDAY SONG \~Ai wo Utau Shinigami\~ another record (PS Vita, PCSG00912): English fan translation

Unofficial fan translation for the **Vita3K** emulator. You need your own copy of the game, installed in Vita3K.
Made for the Vita3K emulator (Windows, Linux, Mac, Android). Not tested on a real PS Vita.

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

There are three steps on every system: **(1)** find two folders, **(2)** patch `sn.bin`, **(3)** copy the menu patch.
Always keep a backup copy of the original `sn.bin`.

### Step 1: find the two folders

| | Game folder (contains `sn.bin`) | Vita3K `patch` folder (for the menu text) |
|---|---|---|
| **Windows** | `%APPDATA%\Vita3K\Vita3K\ux0\app\PCSG00912\data\` | the `patch` folder next to `Vita3K.exe` |
| **Linux** (AppImage or installed) | `~/.local/share/Vita3K/Vita3K/ux0/app/PCSG00912/data/` | `~/.local/share/Vita3K/patch/` |
| **Mac** | `~/Library/Application Support/Vita3K/Vita3K/fs/ux0/app/PCSG00912/data/` | `~/Library/Application Support/Vita3K/patch/` |
| **Android** | `Android/data/org.vita3k.emulator/files/vita/ux0/app/PCSG00912/data/` | `Android/data/org.vita3k.emulator/files/patch/` |

If the game folder is not there: in Vita3K (desktop) use **File > Open Pref Path**; it opens the folder that contains `ux0`.
If you changed Vita3K's storage location, use that folder instead.

Hidden folders: on Linux press **Ctrl+H** in the file manager; on Mac press **Cmd+Shift+.** in Finder
(or use **Go > Go to Folder** and paste the path); on Windows paste the path into the Explorer address bar.
If a `patch` folder does not exist, create it.

### Step 2: patch `sn.bin`

**Easiest, any system (Windows, Mac, Linux, Android): Rom Patcher JS in your web browser**
1. Copy `sn.bin` from the game folder somewhere safe (this is your backup).
2. Open <https://www.marcrobledo.com/RomPatcher.js/>. It runs in your browser; nothing is uploaded.
3. **ROM file:** choose `sn.bin`. **Patch file:** choose `sn_english.xdelta`. Click **Apply patch**.
4. The browser downloads the patched file (its name may change, e.g. `sn (patched).bin`).
   Rename it to exactly `sn.bin` and put it into the game folder, replacing the old one.

**Alternatives**
- Windows / Mac: **Delta Patcher** (original file: `sn.bin`, patch: `sn_english.xdelta`).
- Linux (Mint, Ubuntu, Debian) terminal:
  ```
  sudo apt install xdelta3
  cd ~/.local/share/Vita3K/Vita3K/ux0/app/PCSG00912/data
  cp -n sn.bin sn.bin.backup
  xdelta3 -d -s sn.bin ~/Downloads/sn_english.xdelta sn_new.bin && mv sn_new.bin sn.bin
  ```

Check (optional): the patched `sn.bin` has MD5 `238d384f063e79a140d376309c0e9bcb`.

**Error "checksum mismatch" / "source file is incorrect"?** Your `sn.bin` is not the original: check its MD5.
If it is `238d384f063e79a140d376309c0e9bcb`, the patch is **already applied** and you are done.
Otherwise it is a different game version (see Requirements). Never patch the same file twice.

### Step 3: menu text (optional)
Copy `PCSG00912_ui_english.txt` into the Vita3K `patch` folder from step 1. Do not rename it.

### Play
Start the game and choose **NEW GAME**. Saves made before patching will not work correctly.

To uninstall, put your backup `sn.bin` back and delete `PCSG00912_ui_english.txt` from the `patch` folder.

### Tested on
- Windows Vita3K: tested. Linux Vita3K (AppImage): tested. Mac Vita3K: folder paths confirmed.
- Android: the folder paths above are the usual Vita3K locations but were not tested by the translator.
  If yours differ, please open an issue so the instructions can be fixed.

## Notes
- Names follow the translator's glossary (e.g. Hotori, Zen, Rikka, Shizuru, Sora, Aira); shinigami and honorifics are kept.
- Problems: open an issue with a screenshot and the line of text.

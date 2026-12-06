#!/usr/bin/env bash
# Build the shareable English patch into release/ (needs: sudo apt install xdelta3)
#   bash tools/make_release.sh builds/sn_english_v1.1.bin
set -euo pipefail
cd "$(dirname "$0")/.."
PATCHED="${1:?usage: bash tools/make_release.sh builds/sn_english_vX.Y.bin}"
ORIGINAL=game/sn_installed.bin
mkdir -p release
xdelta3 -e -9 -f -s "$ORIGINAL" "$PATCHED" release/sn_english.xdelta
cp builds/PCSG00912_ui_english.txt release/
# put the new patched MD5 into release/README.md (every MD5 there except the original's)
python3 - "$(md5sum < "$ORIGINAL" | cut -d' ' -f1)" "$(md5sum < "$PATCHED" | cut -d' ' -f1)" <<'PY'
import re, sys
original, patched = sys.argv[1], sys.argv[2]
s = open("release/README.md", encoding="utf-8").read()
s = re.sub(r"\b[0-9a-f]{32}\b", lambda m: m.group() if m.group() == original else patched, s)
open("release/README.md", "w", encoding="utf-8").write(s)
PY
# verify the patch recreates the patched file exactly
xdelta3 -d -f -s "$ORIGINAL" release/sn_english.xdelta /tmp/sn_release_check.bin
cmp "$PATCHED" /tmp/sn_release_check.bin && rm /tmp/sn_release_check.bin
echo "original md5: $(md5sum < "$ORIGINAL" | cut -d' ' -f1)"
echo "patched  md5: $(md5sum < "$PATCHED" | cut -d' ' -f1)"
ls -la release/

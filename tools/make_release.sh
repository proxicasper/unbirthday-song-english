#!/usr/bin/env bash
# Build the shareable English patch into release/ (needs: sudo apt install xdelta3)
#   bash tools/make_release.sh [patched sn.bin]   (default: builds/sn_v3_four_rows.bin)
set -euo pipefail
cd "$(dirname "$0")/.."
PATCHED="${1:-builds/sn_v3_four_rows.bin}"
ORIGINAL=game/sn_installed.bin
mkdir -p release
xdelta3 -e -9 -f -s "$ORIGINAL" "$PATCHED" release/sn_english.xdelta
cp builds/PCSG00912_ui_english.txt release/
# verify the patch recreates the patched file exactly
xdelta3 -d -f -s "$ORIGINAL" release/sn_english.xdelta /tmp/sn_release_check.bin
cmp "$PATCHED" /tmp/sn_release_check.bin && rm /tmp/sn_release_check.bin
echo "original md5: $(md5sum < "$ORIGINAL" | cut -d' ' -f1)"
echo "patched  md5: $(md5sum < "$PATCHED" | cut -d' ' -f1)"
ls -la release/

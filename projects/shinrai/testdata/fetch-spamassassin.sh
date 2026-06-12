#!/usr/bin/env bash
# fetch-spamassassin.sh — SpamAssassin public corpus subset → the WS dataset drive.
# License: ODC-PDDL 1.0 / CC0 (verified 2026-06-12 — see LICENSES.md); messages
# were publicly posted per the official readme. Run ON the WS.
set -euo pipefail
DEST="${1:-/mnt/e/ai/datasets/spamassassin}"
BASE="https://spamassassin.apache.org/old/publiccorpus"

if find "$DEST" -type f -name '0*' -print -quit 2>/dev/null | grep -q .; then
  echo "already fetched → $DEST"; exit 0
fi
mkdir -p "$DEST"
curl -fsL -o "$DEST/README.html" "$BASE/readme.html"
for f in 20030228_easy_ham.tar.bz2 20030228_spam.tar.bz2; do
  curl -fL --retry 3 -o "$DEST/$f" "$BASE/$f"
  tar -mxjf "$DEST/$f" -C "$DEST"
done
echo "fetched: ham=$(ls "$DEST/easy_ham" | wc -l) spam=$(ls "$DEST/spam" | wc -l) → $DEST (PDDL/CC0)"

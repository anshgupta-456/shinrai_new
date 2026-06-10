#!/usr/bin/env bash
# ws-datasets-stage.sh — copy vetted Mac fixtures to WS E: archive (P5 Slice E).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/mnt/d/projects/shinrai-ws}"
MAC_REPO="${SHINRAI_MAC_WS:-$HOME/Desktop/SHINRAI-WS}"
SRC="${DATASET_SRC:-$MAC_REPO/projects/shinrai/datasets/fixtures}"
DEST="${DATASET_DEST:-/mnt/e/ai/datasets/shinrai/fixtures}"
MANIFEST_SRC="${MANIFEST_SRC:-$MAC_REPO/projects/shinrai/datasets/MANIFEST.md}"

log() { printf '[ws-datasets-stage] %s\n' "$*"; }
die() { printf '[ws-datasets-stage] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -d "$SRC" ]] || die "source fixtures missing: $SRC"
python3 "${MAC_REPO}/projects/shinrai/datasets/vet.py" --manifest "$MANIFEST_SRC" || die "vet.py failed — refuse to stage"

mkdir -p "$DEST"
rsync -av --checksum "$SRC/" "$DEST/"
cp "$MANIFEST_SRC" "$(dirname "$DEST")/MANIFEST.md"
log "staged $(find "$DEST" -type f | wc -l | tr -d ' ') fixtures → $DEST"
log "manifest → $(dirname "$DEST")/MANIFEST.md"

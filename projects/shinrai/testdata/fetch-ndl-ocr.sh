#!/usr/bin/env bash
# fetch-ndl-ocr.sh — NDL pdmocrdataset-part1 subset → the WS dataset drive.
# License: Public Domain Mark (verified 2026-06-12 — see LICENSES.md).
#
# The git repo (github.com/ndl-lab/pdmocrdataset-part1) holds ONLY README+info.csv;
# the 2,713 images + annotations are distributed as zips on lab.ndl.go.jp
# (verified 2026-06-12 against the repo README — the old clone-and-find approach
# could never fetch images, which is why the first run got 2 files). We pull the
# JSON-format zip (4.8 GB, FULL-resolution scans — the half-size PascalVOC zip
# would understate OCR quality) and keep a deterministic bounded subset of
# image+annotation pairs. Run ON the WS (scratch on ext4 home, subset to E:).
set -euo pipefail
DEST="${1:-/mnt/e/ai/datasets/ndl-ocr-part1}"
N="${2:-80}"   # image+annotation PAIRS to keep (eval subset; full set is large)
ZIP_URL="https://lab.ndl.go.jp/dataset/pdm_ocr_dataset/line/tosho_all_linejson.zip"

if find "$DEST" -name '*.jpg' -print -quit 2>/dev/null | grep -q .; then
  echo "already fetched → $DEST"; exit 0
fi
mkdir -p "$DEST"
SCRATCH=$(mktemp -d ~/ndl-fetch-XXXX)
trap 'rm -rf "$SCRATCH"' EXIT

echo "downloading $ZIP_URL (≈4.8 GB)…"
curl -fL --retry 3 --retry-delay 5 -o "$SCRATCH/ndl.zip" "$ZIP_URL"

# repo metadata for provenance (PDM notation must travel with the data)
curl -fsL -o "$DEST/README.md" "https://raw.githubusercontent.com/ndl-lab/pdmocrdataset-part1/master/README.md"
curl -fsL -o "$DEST/info.csv"  "https://raw.githubusercontent.com/ndl-lab/pdmocrdataset-part1/master/info.csv"

# deterministic subset: first N (sorted) img/<dir>/<stem>.jpg entries paired with
# their json/<dir>/<stem>.json annotation; spread is inherent (sorted across the
# decade/category dirs as the zip orders them).
python3 - "$SCRATCH/ndl.zip" "$DEST" "$N" <<'PY'
import sys, zipfile, posixpath

zip_path, dest, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
zf = zipfile.ZipFile(zip_path)
names = zf.namelist()
imgs = sorted(p for p in names if "/img/" in p and p.lower().endswith((".jpg", ".jpeg")))
ann = {}
for p in names:
    if "/json/" in p and p.lower().endswith(".json"):
        ann[posixpath.splitext(posixpath.basename(p))[0]] = p

pairs, missing = [], 0
for img in imgs:
    stem = posixpath.splitext(posixpath.basename(img))[0]
    j = ann.get(stem)
    if j is None:
        missing += 1
        continue
    pairs.append((img, j))
    if len(pairs) >= n:
        break

for img, j in pairs:
    zf.extract(img, dest)
    zf.extract(j, dest)
print(f"extracted {len(pairs)} image+json pairs (skipped {missing} unpaired) → {dest}")
PY

echo "fetched $(find "$DEST" -type f | wc -l) files → $DEST (PDM; keep the notation)"

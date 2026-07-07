#!/usr/bin/env bash
# PixelRAG + Unlimited-OCR Factory doc lane smoke — WS only.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SAMPLE="${1:-${ROOT}/projects/shinrai/factory/eval/corpus/handwritten-sketch/images/plate_with_hole.png}"
FACTORY_IMAGE="${FACTORY_EVAL_IMAGE:-shinrai-product-factory:latest}"

if [[ ! -f "$SAMPLE" ]]; then
  echo "sample not found: $SAMPLE" >&2
  exit 1
fi

export FACTORY_DOC_LANE=pixelrag
export FACTORY_UNLIMITED_OCR_URL="${FACTORY_UNLIMITED_OCR_URL:-http://127.0.0.1:9011}"
export FACTORY_QWEN9B_DOC_URL="${FACTORY_QWEN9B_DOC_URL:-http://127.0.0.1:8009/v1}"
export FACTORY_PIXELRAG_MAX_PAGES="${FACTORY_PIXELRAG_MAX_PAGES:-4}"

docker run --rm --network host \
  -v "${ROOT}/projects/shinrai/factory:/factory:ro" \
  -v "$(dirname "$SAMPLE"):/sample:ro" \
  -e PYTHONPATH=/factory/vision:/factory/kernel \
  -e FACTORY_DOC_LANE=pixelrag \
  -e FACTORY_UNLIMITED_OCR_URL="$FACTORY_UNLIMITED_OCR_URL" \
  -e FACTORY_QWEN9B_DOC_URL="$FACTORY_QWEN9B_DOC_URL" \
  -e FACTORY_PIXELRAG_MAX_PAGES="$FACTORY_PIXELRAG_MAX_PAGES" \
  "$FACTORY_IMAGE" \
  python3 - <<PY
import asyncio
from pathlib import Path
from pixelrag_doc import pixelrag_doc_markdown

sample = Path("/sample") / "$(basename "$SAMPLE")"

async def main():
    md, meta = await pixelrag_doc_markdown(sample)
    print("lane:", meta.get("lane"), "pages:", meta.get("page_count"), "fused:", meta.get("fused_pages"))
    if not md:
        print("FAIL: no markdown")
        raise SystemExit(1)
    print("--- markdown preview (first 1200 chars) ---")
    print(md[:1200])
    if len(md) < 40:
        print("FAIL: markdown too short")
        raise SystemExit(1)
    print("OK pixelrag doc lane")

asyncio.run(main())
PY

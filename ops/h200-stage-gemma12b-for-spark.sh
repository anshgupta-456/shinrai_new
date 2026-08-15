#!/usr/bin/env bash
# Stage Gemma 4 12B QAT into the Spark plugin dir (NO enable / NO flip).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Today: Factory uses the H200 sidecar :8005 (cold/auto-warm).
# Later:  bash ops/h200-spark-enable-factory-vision-12b.sh
#         then FACTORY_12B_PLANE=spark on the laptop.
#
# Run ON H200:
#   bash ops/h200-stage-gemma12b-for-spark.sh
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
WEIGHT_DIR="${GEMMA12B_DIR:-$HOME/ansh/models/gemma-4-12B-it}"
WEIGHT="${GEMMA12B_WEIGHT:-$WEIGHT_DIR/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf}"
MMPROJ="${GEMMA12B_MMPROJ:-$WEIGHT_DIR/mmproj-F16.gguf}"
PLUGIN="$SPARK_ROOT/models/gemma-4-12b-it"

[[ -f "$WEIGHT" ]] || { echo "ERROR: missing $WEIGHT — run ops/h200-download-gemma12b-qat-q4.sh" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || { echo "ERROR: missing $MMPROJ" >&2; exit 1; }
[[ -f "$PLUGIN/model.yaml" ]] || { echo "ERROR: missing $PLUGIN/model.yaml — sync repo" >&2; exit 1; }

echo "== stage Spark plugin gemma-4-12b-it (weights only; not enabled) =="
ln -sfn "$WEIGHT" "$PLUGIN/weights.gguf"
ln -sfn "$MMPROJ" "$PLUGIN/mmproj.gguf"
# Dev AcceptUnsigned needs a signature *file*; do not commit.
printf 'dummy\n' > "$PLUGIN/model.yaml.minisig"

# Patch measured weight_bytes (main + mmproj) into the live checkout manifest.
WB=$(( $(stat -c%s "$WEIGHT") + $(stat -c%s "$MMPROJ") ))
python3 - <<PY
from pathlib import Path
p = Path(r"""$PLUGIN/model.yaml""")
text = p.read_text(encoding="utf-8")
import re
text2, n = re.subn(r"(weight_bytes:\s*)\d+", r"\g<1>$WB", text, count=1)
if n != 1:
    raise SystemExit(f"failed to patch weight_bytes (n={n})")
p.write_text(text2, encoding="utf-8")
print(f"weight_bytes={$WB}")
PY

ls -l "$PLUGIN/weights.gguf" "$PLUGIN/mmproj.gguf" "$PLUGIN/model.yaml"
echo
echo "STAGED for Spark (not resident)."
echo "  Temporary Factory plane: sidecar :8005  (FACTORY_12B_PLANE=sidecar)"
echo "  Future Spark plane:      alias factory-vision-12b"
echo "    enable when ready: bash ops/h200-spark-enable-factory-vision-12b.sh"
echo "    laptop:            FACTORY_12B_PLANE=spark"

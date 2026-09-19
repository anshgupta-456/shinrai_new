#!/usr/bin/env bash
# Stage Gemma 4 26B-A4B mmproj into the Spark genius plugin.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Prerequisites (on H200):
#   bash ops/h200-download-gemma26b-mmproj.sh
#   Spark running (genius currently text-only on :8082 without --mmproj)
#
# This script:
#   1. Symlinks mmproj.gguf beside weights.gguf in the plugin dir
#   2. Ensures runtime.mmproj: mmproj.gguf is set in model.yaml
#   3. Does NOT inflate weight_bytes — measure_weights is main-GGUF-only;
#      main+mmproj (~8% drift) would quarantine past the 5% reconcile gate.
#
# After staging, RELOAD the genius so llama-server argv gains --mmproj, then:
#   a tiny image chat completion must NOT return "image input is not supported".
#
# Run ON H200:
#   bash ops/h200-stage-gemma26b-mmproj.sh
set -euo pipefail

SPARK_ROOT="${SPARK_ROOT:-$HOME/ansh/shinrai/shinrai_new/projects/spark}"
WEIGHT_DIR="${GEMMA26B_DIR:-$HOME/ansh/models/gemma-4-26B-A4B-it}"
WEIGHT="${GEMMA26B_WEIGHT:-$WEIGHT_DIR/gemma-4-26B-A4B-it-Q4_0.gguf}"
MMPROJ="${GEMMA26B_MMPROJ:-$WEIGHT_DIR/mmproj-F16.gguf}"
PLUGIN="$SPARK_ROOT/models/gemma-4-26b-a4b-qat"

[[ -f "$WEIGHT" ]] || { echo "ERROR: missing $WEIGHT" >&2; exit 1; }
[[ -f "$MMPROJ" ]] || {
  echo "ERROR: missing $MMPROJ — run ops/h200-download-gemma26b-mmproj.sh" >&2
  exit 1
}
[[ -f "$PLUGIN/model.yaml" ]] || { echo "ERROR: missing $PLUGIN/model.yaml — sync repo" >&2; exit 1; }

echo "== stage Spark plugin gemma-4-26b-a4b-qat mmproj =="
ln -sfn "$WEIGHT" "$PLUGIN/weights.gguf"
ln -sfn "$MMPROJ" "$PLUGIN/mmproj.gguf"
[[ -f "$PLUGIN/model.yaml.minisig" ]] || printf 'dummy\n' > "$PLUGIN/model.yaml.minisig"

export PLUGIN_YAML="$PLUGIN/model.yaml"
python3 - <<'PY'
from pathlib import Path
import os, re
p = Path(os.environ["PLUGIN_YAML"])
text = p.read_text(encoding="utf-8")
if re.search(r"(?m)^\s*mmproj:\s*", text) is None:
    text2, n = re.subn(
        r"(?m)^(  runner_image:.*\n)",
        r"\1  mmproj: mmproj.gguf\n",
        text,
        count=1,
    )
    if n != 1:
        raise SystemExit(f"failed to insert runtime.mmproj (n={n})")
    text = text2
else:
    text, _ = re.subn(r"(?m)^(\s*mmproj:\s*).*$", r"\1mmproj.gguf", text, count=1)
p.write_text(text, encoding="utf-8")
print("runtime.mmproj=mmproj.gguf")
print("weight_bytes unchanged (main GGUF only — see model.yaml comment)")
PY

ls -l "$PLUGIN/weights.gguf" "$PLUGIN/mmproj.gguf"
echo
echo "STAGED. Genius must be RELOADED so llama-server gets --mmproj."
echo "  Restart Spark / re-enable the pinned genius alias, then image-probe :8910."

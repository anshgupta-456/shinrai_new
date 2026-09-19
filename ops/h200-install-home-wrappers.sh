#!/usr/bin/env bash
# h200-install-home-wrappers.sh — replace stray $HOME copies with checkout wrappers.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the H200:
#   bash ops/h200-install-home-wrappers.sh
#
# Why: copies of ops/*.sh in $HOME compute ROOT as dirname/.. of $HOME (= /home),
# so `bash ~/shinrai-h200-up.sh` never finds the checkout. Canonical scripts live
# in $SHINRAI_WS_ROOT/ops/. This leaves a 4-line wrapper at the old path.
set -euo pipefail

ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
STAMP="$(date +%Y%m%d-%H%M%S)"
ARCHIVE="$HOME/ansh/shinrai/home-strays/$STAMP"

[[ -d "$ROOT/ops" ]] || { echo "ERROR: checkout missing: $ROOT" >&2; exit 1; }
mkdir -p "$ARCHIVE"

is_wrapper() {
  grep -q 'SHINRAI home wrapper' "$1" 2>/dev/null
}

archive_if_real() {
  local src="$1"
  [[ -e "$src" ]] || return 0
  if [[ -L "$src" ]]; then
    echo "  skip symlink $src"
    return 0
  fi
  if is_wrapper "$src"; then
    echo "  already wrapper: $src"
    return 0
  fi
  mv "$src" "$ARCHIVE/"
  echo "  archived $(basename "$src") → $ARCHIVE/"
}

write_wrapper() {
  local dest="$1" rel="$2"
  cat >"$dest" <<EOF
#!/usr/bin/env bash
# SHINRAI home wrapper — do not edit. Canonical: \$SHINRAI_WS_ROOT/$rel
ROOT="\${SHINRAI_WS_ROOT:-\$HOME/ansh/shinrai/shinrai_new}"
exec bash "\$ROOT/$rel" "\$@"
EOF
  chmod +x "$dest"
  echo "  wrapper $dest → $rel"
}

echo "== archive stray home scripts =="
archive_if_real "$HOME/shinrai-h200-up.sh"
archive_if_real "$HOME/h200-1gpu-plane.sh"
archive_if_real "$HOME/start-qwen9b-8009.sh"
archive_if_real "$HOME/audit.sh"
if [[ -f "$HOME/backup_stage0.json" ]]; then
  mkdir -p "$ROOT/projects/shinrai/desktop/stage0/results"
  dest="$ROOT/projects/shinrai/desktop/stage0/results/stage0-linux-h200-raw-2026-08-03.json"
  if [[ ! -f "$dest" ]]; then
    mv "$HOME/backup_stage0.json" "$dest"
    echo "  moved backup_stage0.json → $dest"
  else
    mv "$HOME/backup_stage0.json" "$ARCHIVE/"
    echo "  archived backup_stage0.json (checkout already has results copy)"
  fi
fi

echo "== install wrappers =="
write_wrapper "$HOME/shinrai-h200-up.sh" "ops/shinrai-h200-up.sh"
write_wrapper "$HOME/h200-1gpu-plane.sh" "ops/h200-1gpu-plane.sh"
write_wrapper "$HOME/start-qwen9b-8009.sh" "ops/h200-start-qwen9b-8009.sh"
write_wrapper "$HOME/audit.sh" "ops/h200-box-audit.sh"

echo "== bashrc SHINRAI_WS_ROOT =="
BASHRC="$HOME/.bashrc"
MARKER="# SHINRAI H200 — canonical checkout"
if [[ -f "$BASHRC" ]] && grep -qF "$MARKER" "$BASHRC"; then
  echo "  already present"
else
  cat >>"$BASHRC" <<'EOF'

# SHINRAI H200 — canonical checkout
export SHINRAI_WS_ROOT="${SHINRAI_WS_ROOT:-$HOME/ansh/shinrai/shinrai_new}"
EOF
  echo "  appended to $BASHRC"
fi

echo "== remove empty Windows-path junk in \$HOME =="
# Failed scp/mkdir of Windows paths: "C:UsersAnsh", " 2", ";", empty chmod/700.
rmdir "$HOME/ 2" 2>/dev/null && echo "  rmdir ' 2'" || true
rmdir "$HOME/700" 2>/dev/null && echo "  rmdir 700" || true
rmdir "$HOME/chmod" 2>/dev/null && echo "  rmdir chmod" || true
rmdir "$HOME/C:UsersAnsh" 2>/dev/null && echo "  rmdir C:UsersAnsh" || true
rm -f "$HOME/;" 2>/dev/null && echo "  rm ';'" || true
# "Ansh Gupta/ansh/shinrai" split into ~/Gupta/ansh/shinrai
if [[ -d "$HOME/Gupta/ansh/shinrai" ]]; then
  find "$HOME/Gupta" -depth -type d -empty -delete 2>/dev/null || true
  echo "  pruned empty ~/Gupta tree"
fi

echo
echo "LEFT IN \$HOME ON PURPOSE (runtime, not source):"
echo "  models/ llamacpp/ ollama/ miniconda3/ cudalibs/ logs/ .shinrai/"
echo "  asr-phase2/   GPU ASR experiment on :8311 (docs/MEETING-INTELLIGENCE-HANDOFF.md)"
echo "  gbrain-meetings/  live sqlite — not git"
echo
echo "Canonical checkout: $ROOT"
echo "Archived strays:    $ARCHIVE"
echo "Verify: bash ~/shinrai-h200-up.sh --help | head -n 8"

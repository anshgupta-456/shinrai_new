#!/usr/bin/env bash
# Remove the temporary Pipeline Inspector developer surface, completely.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# The Inspector was built to be deleted. Everything it owns lives in two
# directories plus this script and its containment test — there is no residue in
# globals.css, coreClient.ts, the sketch page, the nav, or the backend.
#
# That is not an aspiration: tests/unit/inspector_containment.test.mts asserts it
# on every commit, so if someone leaks an inspector reference into shared code the
# suite goes red that day rather than on removal day.
#
#   Usage:  bash ops/remove-inspector.sh [--dry-run]
#
# After running, `npm run typecheck` in the frontend must still pass. If it does
# not, something imported the Inspector from product code, which the containment
# test exists to prevent.
set -euo pipefail

DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Sanity: refuse to run anywhere that is not this repo.
if [ ! -f "AGENTS.md" ] || [ ! -d "projects/shinrai/frontend" ]; then
    echo "refusing to run: $REPO_ROOT does not look like the SHINRAI repo" >&2
    exit 1
fi

FE="projects/shinrai/frontend"

TARGETS=(
    "$FE/src/app/(shell)/[product]/inspector"
    "$FE/src/app/(shell)/[product]/benchmark"
    "$FE/src/components/inspector"
    "$FE/tests/unit/inspector_containment.test.mts"
    "ops/remove-inspector.sh"
)

# NOTE the read-only backend routes this surface consumes —
#   GET /jobs/{id}/dual-path   GET /corpus/capability      (ADR-0008)
#   GET /jobs/{id}/review      GET /corpus/review          (ADR-0009)
# plus their core-be proxy hops, are deliberately NOT removed. They expose data
# the kernel already computes and persists; that is architecture, not
# scaffolding. The Engineering Review Orchestrator itself
# (kernel/factory_kernel/engineering_review/) is likewise permanent — only the UI
# is temporary.

echo "Pipeline Inspector removal"
echo "  repo: $REPO_ROOT"
echo

for target in "${TARGETS[@]}"; do
    if [ -e "$target" ]; then
        echo "  remove  $target"
        [ "$DRY_RUN" -eq 1 ] || rm -rf -- "$target"
    else
        echo "  absent  $target"
    fi
done

# The Inspector is also embedded under the Sketch page. That is the ONLY product
# file it touches, and every line it added is fenced between INSPECTOR:BEGIN and
# INSPECTOR:END so removal is mechanical rather than a judgement call.
# tests/unit/inspector_containment.test.mts asserts the fences stay balanced.
FENCED_FILES=(
    "$FE/src/app/(shell)/[product]/sketch/page.tsx"
)

for file in "${FENCED_FILES[@]}"; do
    if [ ! -f "$file" ]; then
        echo "  absent  $file"
        continue
    fi
    count=$(grep -c "INSPECTOR:BEGIN" "$file" || true)
    if [ "$count" -eq 0 ]; then
        echo "  clean   $file (no fenced blocks)"
        continue
    fi
    echo "  strip   $file (${count} fenced block(s))"
    [ "$DRY_RUN" -eq 1 ] && continue
    # Delete BEGIN..END inclusive. Both fences live on their own lines by
    # construction, so this cannot swallow surrounding code.
    tmp="${file}.inspector-strip"
    sed '/INSPECTOR:BEGIN/,/INSPECTOR:END/d' "$file" > "$tmp"
    mv -- "$tmp" "$file"
done

echo
if [ "$DRY_RUN" -eq 1 ]; then
    echo "dry run — nothing was deleted."
    exit 0
fi

# Prove the removal was total. Any surviving reference is a leak the containment
# test should have caught, so report it loudly rather than exiting clean.
LEAKS=$(grep -rIl --exclude-dir=node_modules --exclude-dir=.next \
    -e "INSPECTOR:FILE" -e "components/inspector" -e "FACTORY_INSPECTOR" \
    "$FE/src" "$FE/tests" 2>/dev/null || true)

if [ -n "$LEAKS" ]; then
    echo "INCOMPLETE — these files still reference the Inspector:" >&2
    echo "$LEAKS" >&2
    exit 1
fi

echo "removed cleanly — no surviving references."
echo "next: (cd $FE && npm run typecheck) to confirm nothing depended on it."

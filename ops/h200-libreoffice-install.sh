#!/usr/bin/env bash
# Root-free LibreOffice for the ingest sidecar's office -> PDF lane.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Files renders PDFs with pdf.js; office formats reach the same viewer by being
# converted first (shinrai_ingest/office_pdf.py, sidecar POST /convert-pdf).
# Without this binary that endpoint answers 503 and the viewer falls back to the
# reconstructed preview — correct, but not the document as it looks.
#
# The H200 has NO sudo, so `apt install libreoffice` is unavailable. The official
# .deb tarball is unpacked into $HOME instead: no root, no FUSE, nothing touched
# outside the home directory.
#
# Usage on the H200:
#   bash ops/h200-libreoffice-install.sh
#   LO_VERSION=26.2.5 bash ops/h200-libreoffice-install.sh   # pin a version
#
# Verify:  ~/opt/libreoffice/program/soffice --version
set -euo pipefail

VER="${LO_VERSION:-26.2.5}"
PREFIX="${LO_PREFIX:-$HOME/opt/libreoffice}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ -x "$PREFIX/program/soffice" ]; then
  echo "[libreoffice] already installed: $("$PREFIX/program/soffice" --version 2>/dev/null | head -1)"
  echo "[libreoffice] binary: $PREFIX/program/soffice"
  exit 0
fi

URL="https://download.documentfoundation.org/libreoffice/stable/${VER}/deb/x86_64/LibreOffice_${VER}_Linux_x86-64_deb.tar.gz"
echo "== downloading LibreOffice ${VER} (~208MB) =="
curl -fSL --retry 3 -o "$WORK/lo.tar.gz" "$URL"

echo "== unpacking =="
tar -xzf "$WORK/lo.tar.gz" -C "$WORK"
DEBDIR="$(find "$WORK" -maxdepth 2 -type d -name DEBS | head -1)"
[ -n "$DEBDIR" ] || { echo "ERROR: no DEBS directory in the tarball" >&2; exit 1; }

mkdir -p "$WORK/root"
for d in "$DEBDIR"/*.deb; do dpkg-deb -x "$d" "$WORK/root"; done

INSTALLED="$(find "$WORK/root/opt" -maxdepth 1 -type d -name 'libreoffice*' | head -1)"
[ -n "$INSTALLED" ] || { echo "ERROR: no /opt/libreoffice* after extract" >&2; exit 1; }
mkdir -p "$(dirname "$PREFIX")"
rm -rf "$PREFIX"
mv "$INSTALLED" "$PREFIX"

echo "== verify =="
"$PREFIX/program/soffice" --version
du -sh "$PREFIX" | awk '{print "  installed size: " $1}'
echo "  binary: $PREFIX/program/soffice"
echo
echo "office_pdf.py finds this automatically; override with SHINRAI_SOFFICE_BIN."

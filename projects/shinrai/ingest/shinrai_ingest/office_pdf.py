"""Office → PDF via headless LibreOffice, for faithful in-app preview.

The Files viewer renders PDFs with pdf.js. Office formats had no visual preview
at all — only a reconstruction of headings/tables/paragraphs from the parse,
which does not look like the document. Converting to PDF lets the SAME viewer
show a .pptx or .xlsx as it actually is.

CONVERSION ONLY. This never parses, chunks, embeds, or writes anything: it takes
bytes, returns PDF bytes. Extraction keeps flowing through the normal ingest
lane, so citation geometry is unaffected.

Two hard-won rules from this repo are load-bearing here:

  · The engine is a DIRECT child with ``timeout=`` (the ODL JVM hang, AGENTS §5).
    ``soffice`` can wedge on a malformed document; a timeoutless child would
    wedge the sidecar with it.

  · Every call gets its OWN ``-env:UserInstallation`` profile. LibreOffice
    serialises on a shared profile — two concurrent conversions would block each
    other, and a crashed run can leave a lock that makes every later run hang.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

# Formats worth converting. PDFs are already PDFs; images render natively.
CONVERTIBLE_EXTENSIONS = frozenset(
    {
        ".pptx", ".ppt", ".odp",
        ".docx", ".doc", ".odt", ".rtf",
        ".xlsx", ".xls", ".ods", ".csv", ".tsv",
    }
)

DEFAULT_TIMEOUT_S = int(os.environ.get("SHINRAI_OFFICE_PDF_TIMEOUT", "180"))
# A soffice that is present but broken must fail the request, not hang the box.
_CANDIDATE_BINARIES = (
    os.environ.get("SHINRAI_SOFFICE_BIN", "").strip(),
    os.path.expanduser("~/opt/libreoffice/program/soffice"),
    "/usr/bin/soffice",
    "/usr/bin/libreoffice",
)


class OfficeConvertError(RuntimeError):
    """Conversion failed — the caller decides the honest degrade."""


def soffice_binary() -> str | None:
    """The LibreOffice executable, or None when the host has no converter."""
    for candidate in _CANDIDATE_BINARIES:
        if not candidate:
            continue
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    found = shutil.which("soffice") or shutil.which("libreoffice")
    return found


# Settings for the throwaway profile. The documents converted here arrive from outside (mail attachments): LibreOffice must never
# update links, fetch linked images or run macros while opening one, or a document could make this host call any URL it names
# (an internal service, a metadata address, a tracking server). UpdateDocMode 0 = never update links; MacroSecurityLevel 3 = run
# no macros; DisableMacrosExecution is the hard switch; BlockUntrustedRefererLinks stops fetches for linked graphics.
NO_FETCH_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="UpdateDocMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>1</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>1</value></prop></item>
</oor:items>
"""


def _write_no_fetch_profile(profile: Path) -> None:
    """Seed the per-call profile with NO_FETCH_SETTINGS (LibreOffice reads user/registrymodifications.xcu at start)."""
    user = profile / "user"
    user.mkdir(parents=True, exist_ok=True)
    (user / "registrymodifications.xcu").write_text(NO_FETCH_SETTINGS, encoding="utf-8")


def is_convertible(filename: str) -> bool:
    return Path(filename).suffix.lower() in CONVERTIBLE_EXTENSIONS


def convert_to_pdf(
    data: bytes,
    filename: str,
    timeout_s: int = DEFAULT_TIMEOUT_S,
) -> bytes:
    """Office bytes → PDF bytes. Raises OfficeConvertError on any failure."""
    if not data:
        raise OfficeConvertError("empty input")
    suffix = Path(filename).suffix.lower()
    if suffix not in CONVERTIBLE_EXTENSIONS:
        raise OfficeConvertError(f"unsupported extension: {suffix or '(none)'}")
    binary = soffice_binary()
    if binary is None:
        raise OfficeConvertError("no LibreOffice on this host")

    with tempfile.TemporaryDirectory(prefix="shinrai-office-") as work:
        workdir = Path(work)
        # A private profile per call: LibreOffice serialises on a shared one, and
        # a stale lock from a crashed run makes every later run hang.
        profile = workdir / "profile"
        _write_no_fetch_profile(profile)
        outdir = workdir / "out"
        outdir.mkdir()
        # The stem is ours, not the caller's: soffice derives the output name
        # from it, and a hostile name must not steer where bytes land.
        src = workdir / f"input{suffix}"
        src.write_bytes(data)

        try:
            proc = subprocess.run(
                [
                    binary,
                    "--headless",
                    "--norestore",
                    "--invisible",
                    "--nolockcheck",
                    "--nodefault",
                    f"-env:UserInstallation=file://{profile}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(outdir),
                    str(src),
                ],
                capture_output=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise OfficeConvertError(f"conversion timed out after {timeout_s}s") from exc
        except OSError as exc:
            raise OfficeConvertError(f"could not run LibreOffice: {exc}") from exc

        produced = sorted(outdir.glob("*.pdf"))
        if not produced:
            detail = (proc.stderr or proc.stdout or b"")[:200].decode("utf-8", "replace").strip()
            raise OfficeConvertError(f"no PDF produced (rc={proc.returncode}) {detail}".strip())

        pdf = produced[0].read_bytes()
        # soffice can exit 0 having written a stub; a PDF starts with %PDF-.
        if not pdf.startswith(b"%PDF-"):
            raise OfficeConvertError("output is not a PDF")
        return pdf

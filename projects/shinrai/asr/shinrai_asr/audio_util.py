"""Audio normalize helpers — ffmpeg prep before whisper (QTA + exotic containers).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import subprocess
import tempfile

# Apple QuickTime Audio (iPhone 16 Pro+ voice memos) — spatial APAC + AAC fallback.
_QTA_EXTRACT = (".qta",)


def prepare_for_whisper(src_path: str, ext: str) -> tuple[str, str | None]:
    """Return (path_for_whisper, temp_path_to_delete).

    QTA and other multi-track containers: extract the first audio stream (AAC
    stereo fallback on QTA) to 16 kHz mono WAV for stable whisper + diarization.
    """
    ext = ext.lower()
    if ext not in _QTA_EXTRACT:
        return src_path, None

    out = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    out.close()
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        src_path,
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-codec:a",
        "pcm_s16le",
        out.name,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if proc.returncode != 0:
        try:
            os.unlink(out.name)
        except OSError:
            pass
        tail = (proc.stderr or "")[-400:]
        raise RuntimeError(f"ffmpeg qta extract failed: {tail}")
    return out.name, out.name

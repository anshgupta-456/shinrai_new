"""SHINRAI on-prem stub — the TTS capability is REMOVED from shipped SKUs.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Replaces upstream tools/tts_tool.py (hermes-agent @68a997f). Every upstream TTS backend
is a cloud service (Edge/Microsoft, OpenAI audio, ElevenLabs, MiniMax, xAI, Gemini) and
the default Edge path even pip-installed itself silently at first use — both violate the
SHINRAI zero-egress invariant. SHINRAI voice = server-side faster-whisper ASR + the 26B;
speech synthesis is not a product capability. This stub preserves the lazy-import surface
(cli.py, hermes_cli/voice.py, hermes_cli/web_server.py, gateway/run.py,
gateway/platforms/base.py) as inert no-ops and registers NO tool.
"""
from __future__ import annotations

import json
from typing import Any

_REMOVED = "TTS capability removed (SHINRAI on-prem build)"


def check_tts_requirements() -> bool:
    """No TTS backend exists in this build."""
    return False


def text_to_speech_tool(*args: Any, **kwargs: Any) -> str:
    return json.dumps({"error": _REMOVED}, ensure_ascii=False)


def _strip_markdown_for_tts(text: str, *args: Any, **kwargs: Any) -> str:
    return text


def _load_tts_config(*args: Any, **kwargs: Any) -> dict:
    return {}


def _get_provider(*args: Any, **kwargs: Any) -> str:
    return "disabled"


def _import_elevenlabs(*args: Any, **kwargs: Any):
    raise ImportError(_REMOVED)


def _import_sounddevice(*args: Any, **kwargs: Any):
    raise ImportError(_REMOVED)


def _import_edge_tts(*args: Any, **kwargs: Any):
    raise ImportError(_REMOVED)


def stream_tts_to_speaker(*args: Any, **kwargs: Any) -> None:
    raise RuntimeError(_REMOVED)

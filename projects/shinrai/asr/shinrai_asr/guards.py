"""Guards for the ASR sidecar — clone of the ingest doctrine (P9·1).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Fail-closed: ns required (defense-in-depth; Node owns the namespace), size cap,
extension allowlist, duration cap after容器probe. Bilingual rejections.
"""
from __future__ import annotations

MAX_UPLOAD_BYTES = 250 * 1024 * 1024
MAX_DURATION_S = 3 * 60 * 60
MAX_TENANT_LEN = 128
VALID_PRODUCTS = {"corporate", "education", "factory"}
ALLOWED_EXTENSIONS = {
    ".m4a",
    ".mp3",
    ".wav",
    ".webm",
    ".ogg",
    ".aac",
    ".mp4",
    ".flac",
    ".opus",
    ".qta",
    ".caf",
    ".aiff",
    ".aif",
    ".aifc",
    ".m4r",
    ".amr",
    ".3gp",
    ".wma",
    ".mov",
    ".mkv",
    ".mpeg",
    ".mpga",
    ".weba",
}


class GuardRejection(Exception):
    def __init__(self, status_code: int, detail_en: str, detail_ja: str) -> None:
        super().__init__(detail_en)
        self.status_code = status_code
        self.detail_en = detail_en
        self.detail_ja = detail_ja


def require_ns(tenant_id: object, product: object) -> tuple[str, str]:
    """Mirror of the ingest sidecar / BE product.ts: exact strings only.
    Lists (duplicate multipart fields) are not str → rejected (smuggling)."""
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise GuardRejection(422, "tenant_id is required", "tenant_id は必須です")
    if len(tenant_id) > MAX_TENANT_LEN or any(
        ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in tenant_id
    ):
        raise GuardRejection(422, "tenant_id is invalid", "tenant_id が不正です")
    if not isinstance(product, str) or product not in VALID_PRODUCTS:
        raise GuardRejection(422, "product is invalid", "product が不正です")
    return tenant_id, product


def check_upload_size(n: int) -> None:
    if n <= 0:
        raise GuardRejection(422, "file is required", "file は必須です")
    if n > MAX_UPLOAD_BYTES:
        raise GuardRejection(413, "file too large", "ファイルが大きすぎます")


def check_extension(filename: str) -> str:
    dot = filename.rfind(".")
    ext = filename[dot:].lower() if dot >= 0 else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise GuardRejection(
            415,
            f"unsupported audio format {ext or '(none)'}",
            f"未対応の音声形式です {ext or '(なし)'}",
        )
    return ext


def check_duration(seconds: float) -> None:
    if seconds <= 0:
        raise GuardRejection(422, "audio has no duration", "音声の長さが取得できません")
    if seconds > MAX_DURATION_S:
        raise GuardRejection(413, "audio longer than 3 hours", "3時間を超える音声は未対応です")

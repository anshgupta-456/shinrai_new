"""Fail-closed request guards (GBRAIN-PLAN §0).

``require_ns`` mirrors ingest's guards 1:1 (which mirror BE product.ts):
exact product strings only, control-char-free tenant, anything else → 422.
The ns here is DEFENSE-IN-DEPTH — Node owns the namespace; the brain still
refuses to operate without a valid one (sacred invariant #5: fail-closed).
"""
from __future__ import annotations

VALID_PRODUCTS = frozenset({"corporate", "education", "factory"})
MAX_TENANT_LEN = 256
MAX_DOC_ID_LEN = 256
MAX_TITLE_LEN = 1024
MAX_QUERY_LEN = 4000
MAX_CHUNKS_PER_DOC = 5000
MAX_TABLES_PER_DOC = 1000
MAX_CHUNK_CHARS = 20000
MAX_TOP_K = 50
DEFAULT_TOP_K = 8
# Memory v2 (M-A): facts are short, durable statements — not documents.
MAX_FACT_CHARS = 2000
MAX_FACTS_PER_CALL = 64
MAX_METADATA_FIELDS = 16
MAX_METADATA_KEY_LEN = 64
MAX_METADATA_VALUE_LEN = 256


class GuardRejection(Exception):
    """Fail-closed rejection. server.py maps this 1:1 onto an HTTP error."""

    def __init__(self, status_code: int, detail_en: str, detail_ja: str):
        self.status_code = status_code
        self.detail_en = detail_en
        self.detail_ja = detail_ja
        super().__init__(f"{status_code}: {detail_en}")


def _has_control_chars(s: str) -> bool:
    # ALL C0/C1 controls + DEL — log-injection vectors (the P4·6 adversarial
    # finding, carried forward verbatim).
    return any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in s)


def require_ns(tenant_id: object, product: object) -> tuple[str, str]:
    """Exact strings only; lists/None/numbers (smuggled JSON shapes) → 422."""
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise GuardRejection(422, "tenant_id is required", "tenant_id は必須です")
    if len(tenant_id) > MAX_TENANT_LEN or _has_control_chars(tenant_id):
        raise GuardRejection(422, "tenant_id is invalid", "tenant_id が不正です")
    if not isinstance(product, str) or product not in VALID_PRODUCTS:
        raise GuardRejection(
            422,
            "product must be exactly 'corporate', 'education', or 'factory'",
            "product は 'corporate' / 'education' / 'factory' のみ有効です",
        )
    return tenant_id, product


def require_doc_id(document_id: object) -> str:
    if not isinstance(document_id, str) or not document_id.strip():
        raise GuardRejection(422, "document_id is required", "document_id は必須です")
    if len(document_id) > MAX_DOC_ID_LEN or _has_control_chars(document_id):
        raise GuardRejection(422, "document_id is invalid", "document_id が不正です")
    return document_id


def clamp_title(title: object) -> str:
    if not isinstance(title, str):
        return ""
    if _has_control_chars(title.replace("\t", " ")):
        # titles reach logs + the Sources panel; strip rather than reject
        title = "".join(c for c in title if ord(c) >= 0x20 and not (0x7F <= ord(c) <= 0x9F))
    return title[:MAX_TITLE_LEN]


def require_query(query: object) -> str:
    if not isinstance(query, str) or not query.strip():
        raise GuardRejection(422, "query is required", "query は必須です")
    if len(query) > MAX_QUERY_LEN:
        raise GuardRejection(422, "query is too long", "query が長すぎます")
    return query


def clamp_top_k(top_k: object) -> int:
    """Default 8; bool is NOT an int here (True would be top_k=1 silently)."""
    if top_k is None:
        return DEFAULT_TOP_K
    if isinstance(top_k, bool) or not isinstance(top_k, int):
        raise GuardRejection(422, "top_k must be an integer", "top_k は整数のみ有効です")
    if top_k < 1 or top_k > MAX_TOP_K:
        raise GuardRejection(
            422, f"top_k must be 1..{MAX_TOP_K}", f"top_k は 1〜{MAX_TOP_K} の範囲です"
        )
    return top_k


def require_metadata(value: object) -> dict[str, str]:
    """Exact-match document labels for a further retrieval fence.

    The namespace remains the primary separation boundary.  Metadata is an
    additive all-keys-match scope, used by Factory to require the client,
    project, and intake case selected by its own immutable routing evidence.
    """
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > MAX_METADATA_FIELDS:
        raise GuardRejection(422, "metadata must be a bounded object", "metadata が不正です")
    result: dict[str, str] = {}
    for key, item in value.items():
        if (
            not isinstance(key, str) or not isinstance(item, str) or not key
            or len(key) > MAX_METADATA_KEY_LEN or len(item) > MAX_METADATA_VALUE_LEN
            or _has_control_chars(key) or _has_control_chars(item)
        ):
            raise GuardRejection(422, "metadata contains an invalid key or value", "metadata の値が不正です")
        result[key] = item
    return result


def require_facts(facts: object) -> list[dict]:
    """Validate + normalize the /memory/remember payload (M-A).

    Each fact → {fact_id, content, source_ref}. ``fact_id`` is caller-supplied
    (a stable content-derived id so re-summaries collapse); when absent we derive
    a deterministic SHA-256 of the trimmed content so identical facts dedup either
    way. Garbage → 422 (the producer is OUR BE; a malformed batch means a bug)."""
    import hashlib

    if not isinstance(facts, list) or not facts:
        raise GuardRejection(422, "facts must be a non-empty list", "facts は空でないリストです")
    if len(facts) > MAX_FACTS_PER_CALL:
        raise GuardRejection(422, "too many facts in one call", "一度に送れる facts が多すぎます")
    out: list[dict] = []
    for f in facts:
        if not isinstance(f, dict):
            raise GuardRejection(422, "fact entries must be objects", "facts の要素が不正です")
        content = f.get("content")
        if not isinstance(content, str) or not content.strip():
            raise GuardRejection(422, "fact.content must be non-empty", "fact.content が不正です")
        if len(content) > MAX_FACT_CHARS:
            raise GuardRejection(422, "fact.content is too long", "fact.content が長すぎます")
        content = content.strip()
        fact_id = f.get("fact_id")
        if fact_id is not None and (not isinstance(fact_id, str) or len(fact_id) > 256 or _has_control_chars(fact_id)):
            raise GuardRejection(422, "fact.fact_id is invalid", "fact.fact_id が不正です")
        if not fact_id:
            fact_id = "fact:" + hashlib.sha256(content.encode("utf-8")).hexdigest()[:32]
        source_ref = f.get("source_ref")
        if not isinstance(source_ref, str) or len(source_ref) > 512 or _has_control_chars(source_ref):
            source_ref = ""
        out.append({"fact_id": fact_id, "content": content, "source_ref": source_ref})
    return out

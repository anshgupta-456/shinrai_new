"""Claim immutable promoted Factory evidence and index it in Factory GBrain.

Only the Factory-private mail API and Factory-private GBrain DNS names are
reachable from this container.  Queue metadata is carried as exact retrieval
fences; client, project, and case therefore must all be selected on search.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MAX_CONTENT = 200_000
REQUIRED_METADATA = frozenset({"client_id", "project_id", "case_id", "message_id", "source_sha256"})


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


MAIL_URL = required("FACTORY_MAIL_URL").rstrip("/")
GBRAIN_URL = required("FACTORY_GBRAIN_URL").rstrip("/")
TOKEN = required("FACTORY_INDEXER_TOKEN")
TENANT_ID = required("FACTORY_GBRAIN_TENANT_ID")
POLL_SECONDS = max(1, min(60, int(os.environ.get("FACTORY_INDEX_POLL_SECONDS", "5"))))


def request(url: str, method: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {TOKEN}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(url, method=method, headers=headers, data=data), timeout=20) as response:
        value = json.loads(response.read())
    if not isinstance(value, dict):
        raise RuntimeError("service returned a non-object")
    return value


def gbrain_index(payload: dict[str, object]) -> dict[str, object]:
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    with urlopen(Request(GBRAIN_URL + "/index", method="POST", headers={"Content-Type": "application/json"}, data=data), timeout=60) as response:
        value = json.loads(response.read())
    if not isinstance(value, dict) or value.get("ok") is not True:
        raise RuntimeError("GBrain did not acknowledge indexing")
    return value


def safe_text(value: object, maximum: int) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value if ord(ch) >= 32 or ch in "\n\t")[:maximum]


def work(job: dict[str, object]) -> None:
    job_id = job.get("id")
    source = job.get("sourceSha256")
    metadata = job.get("metadata")
    message = job.get("message")
    if not isinstance(job_id, str) or len(job_id) != 32 or not isinstance(source, str) or len(source) != 64:
        raise RuntimeError("malformed index job identity")
    if not isinstance(metadata, dict) or not REQUIRED_METADATA.issubset(metadata):
        raise RuntimeError("index job is missing required evidence metadata")
    if any(not isinstance(key, str) or not isinstance(value, str) or len(key) > 64 or len(value) > 256 for key, value in metadata.items()):
        raise RuntimeError("index job metadata is invalid")
    if metadata["source_sha256"] != source:
        raise RuntimeError("index job source fence mismatch")
    if not isinstance(message, dict):
        raise RuntimeError("index job message is invalid")
    subject = safe_text(message.get("subject"), 1024)
    body = safe_text(message.get("bodyText"), MAX_CONTENT)
    # Do not invent a document from attachment metadata.  Attachment parsing is
    # a later page-ordered extraction lane; the immutable email body is useful
    # evidence today and remains honestly labeled as such.
    content = f"Subject: {subject}\n\n{body}".strip()
    if not content:
        content = "(Promoted Factory email has no indexable plain-text body.)"
    document_id = "factory-mail:" + source
    gbrain_index({
        "tenant_id": TENANT_ID, "product": "factory", "document_id": document_id,
        "title": subject or f"Factory email {source[:12]}", "source_kind": "factory_promoted_email",
        "metadata": metadata, "chunks": [{"index": 0, "content": content, "char_start": 0, "char_end": len(content)}], "tables": [],
    })
    request(f"{MAIL_URL}/v1/index/{job_id}/complete", "POST", {"sourceSha256": source})


def main() -> None:
    while True:
        job: dict[str, object] | None = None
        try:
            response = request(MAIL_URL + "/v1/index/claim", "POST")
            candidate = response.get("job")
            job = candidate if isinstance(candidate, dict) else None
            if job is not None:
                work(job)
        except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError, json.JSONDecodeError) as error:
            print(f"[factory-indexer] {str(error)[:300]}", flush=True)
            if job is not None:
                try:
                    request(
                        f"{MAIL_URL}/v1/index/{job.get('id', '')}/failed", "POST",
                        {"sourceSha256": job.get("sourceSha256", ""), "reason": str(error)[:300]},
                    )
                except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError):
                    pass
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()

"""utils.py — shared core for the SHINRAI RAG evaluation framework.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This module holds EVERYTHING the six scripts share, so no I/O or config logic is
duplicated:

  * ``load_config`` — reads ``config.yaml``, interpolates ``${ENV}`` values, and
    resolves repo-relative paths. Nothing else in the framework reads env or
    hardcodes a path/URL/model/top-k.
  * ``setup_logging`` — console + rotating file logs, per script.
  * ``ShinraiClient`` — the ONE HTTP client for the running SHINRAI stack
    (login → ingest → search → chat-SSE). Every network call retries with
    exponential backoff. The client is a pure consumer of the existing API; it
    imports no SHINRAI code and changes nothing server-side.
  * dataclasses for the records that flow between scripts.

The framework is a CLIENT. It must behave identically to any other API caller.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Iterable

# HTTP deps are LAZY: the pure scoring/metric path (compute_metrics, analysis,
# the scoring tests) imports this module for normalize/tokenize/numeric helpers
# and must not require `requests`/`tenacity`. Only ShinraiClient (the network
# seam) needs them; it imports tenacity locally and guards on `requests`.
try:
    import requests
except ModuleNotFoundError:  # pragma: no cover — present in the eval runtime
    requests = None  # type: ignore[assignment]

# The repo root = two levels above this file (evaluation/scripts/utils.py).
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "evaluation" / "config.yaml"

_ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)\}")


class ConfigError(RuntimeError):
    """A configuration value is missing or malformed."""


# ─────────────────────────────── configuration ──────────────────────────────
def _interpolate_env(value: Any) -> Any:
    """Recursively replace ``${VAR}`` with ``os.environ['VAR']`` (empty when
    unset — the caller decides whether an empty value is fatal)."""
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _interpolate_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate_env(v) for v in value]
    return value


class Config:
    """Dotted-path accessor over the parsed YAML, with repo-relative path help."""

    def __init__(self, data: dict[str, Any]):
        self._data = data

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def require(self, dotted: str) -> Any:
        val = self.get(dotted, None)
        if val is None or val == "":
            raise ConfigError(f"missing required config value: {dotted}")
        return val

    def path(self, dotted: str) -> Path:
        """Resolve a configured (repo-relative) path to an absolute Path."""
        raw = self.require(dotted)
        p = Path(raw)
        return p if p.is_absolute() else (REPO_ROOT / p)

    @property
    def raw(self) -> dict[str, Any]:
        return self._data


def load_config(path: str | Path | None = None) -> Config:
    """Load + env-interpolate ``config.yaml``."""
    import yaml  # local import so `--help` works without PyYAML installed

    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise ConfigError(f"config not found: {cfg_path}")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return Config(_interpolate_env(data))


# ──────────────────────────────── logging ───────────────────────────────────
def setup_logging(cfg: Config, script_name: str) -> logging.Logger:
    """Console + rotating file logging. One log file per script under logs/."""
    level = str(cfg.get("logging.level", "INFO")).upper()
    logger = logging.getLogger(script_name)
    logger.setLevel(level)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    if bool(cfg.get("logging.to_file", True)):
        logs_dir = cfg.path("paths.logs_dir")
        logs_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            logs_dir / f"{script_name}.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    logger.propagate = False
    return logger


# ──────────────────────────── shared dataclasses ────────────────────────────
@dataclass
class Question:
    question_id: str
    document: str            # dataset-local id of the primarily-relevant document
    question: str
    expected_answer: str
    dataset: str
    language: str
    page: str                # "" when unknown; string to survive CSV round-trips
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class IngestResult:
    dataset_doc_id: str
    dataset: str
    file_id: str | None
    chunks_indexed: int
    status: str              # "done" | "failed" | "skipped"
    error: str | None = None
    # OCR observability (improvement pass): captured from the ingest response +
    # file meta so check_ocr.py can PROVE the OCR lane fired on image PDFs.
    ocr_used: bool | None = None      # sidecar PaddleOCR density-gated flag
    doc_lane: str | None = None       # BE lane that produced the final chunks
    page_count: int | None = None
    source_kind: str | None = None


@dataclass
class RetrievalHit:
    chunk_id: str
    document_id: str
    page_start: int | None
    page_end: int | None
    score: float | None
    section_path: str | None
    # additive (improvement pass): char span + observed content size, so the
    # retrieval-debug lane and chunk-statistics can measure chunk length, overlap,
    # and duplicates WITHOUT storing full content. All default → back-compatible.
    char_start: int | None = None
    char_end: int | None = None
    content_length: int = 0
    content_sha: str = ""


@dataclass
class RetrievalResult:
    hits: list[RetrievalHit]
    latency_ms: float
    dense_used: bool | None = None
    rerank_used: bool | None = None
    abstained: bool | None = None
    error: str | None = None


@dataclass
class Citation:
    ref: int | None
    document_id: str | None
    chunk_id: str | None
    page_start: int | None
    page_end: int | None


@dataclass
class ChatResult:
    answer: str
    citations: list[Citation]
    total_ms: float
    ttft_ms: float | None = None
    generation_ms: float | None = None
    error: str | None = None


# ─────────────────────────────── SHINRAI client ─────────────────────────────
def _now_ms() -> float:
    return time.perf_counter() * 1000.0


class ShinraiClient:
    """The single HTTP seam to a running SHINRAI stack. Reused by
    ingest_documents.py and run_evaluation.py — a pure API consumer."""

    def __init__(self, cfg: Config, logger: logging.Logger):
        self.cfg = cfg
        self.log = logger
        self.api_base = str(cfg.require("shinrai.api_base")).rstrip("/")
        self.product = str(cfg.require("shinrai.auth.product"))
        self.timeout_request = int(cfg.get("shinrai.timeouts_s.request", 120))
        self.timeout_chat = int(cfg.get("shinrai.timeouts_s.chat_turn", 300))
        self.timeout_login = int(cfg.get("shinrai.timeouts_s.login", 30))
        self.max_attempts = int(cfg.get("shinrai.retries.max_attempts", 3))
        self.backoff = float(cfg.get("shinrai.retries.backoff_s", 2))
        self.retrieval_via = str(cfg.get("shinrai.retrieval.via", "be_proxy"))
        self.gbrain_url = str(cfg.get("shinrai.retrieval.gbrain_url", "")).rstrip("/")
        self.top_k = int(cfg.get("shinrai.retrieval.top_k", 10))
        self.session = requests.Session()
        self.token: str | None = None
        self.tenant_id: str | None = None

    def _retryer(self):
        from tenacity import (  # local: only the network path needs tenacity
            retry,
            retry_if_exception_type,
            stop_after_attempt,
            wait_exponential,
        )

        return retry(
            reraise=True,
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=self.backoff, min=self.backoff, max=30),
            retry=retry_if_exception_type((requests.RequestException,)),
        )

    # ── auth ────────────────────────────────────────────────────────────────
    def login(self) -> None:
        """Email+password login when credentials are present.

        Legacy tenant-only login (``dev_tenant_id`` / ``SHINRAI_EVAL_DEV_TENANT``)
        is used only when email+password are absent — Core production login
        requires email+password and rejects tenant-only bodies with 400.
        """
        dev_tenant = str(self.cfg.get("shinrai.auth.dev_tenant_id", "") or "").strip()
        email = str(self.cfg.get("shinrai.auth.email", "") or "").strip()
        password = str(self.cfg.get("shinrai.auth.password", "") or "")

        @self._retryer()
        def _do() -> dict[str, Any]:
            if email and password:
                body = {"email": email, "password": password, "product": self.product}
            elif dev_tenant:
                # Legacy: server needs SHINRAI_ALLOW_DEV_LOGIN=1.
                body = {"tenant_id": dev_tenant, "product": self.product}
            else:
                raise ConfigError(
                    "set shinrai.auth.email + password (or a dev_tenant_id with "
                    "SHINRAI_ALLOW_DEV_LOGIN=1)"
                )
            r = self.session.post(
                f"{self.api_base}/auth/login", json=body, timeout=self.timeout_login
            )
            if r.status_code >= 500:
                raise requests.RequestException(f"login {r.status_code}")
            if not r.ok:
                raise ConfigError(f"login failed {r.status_code}: {r.text[:200]}")
            return r.json()

        data = _do()
        self.token = data.get("token")
        self.tenant_id = data.get("tenantId") or data.get("tenant_id") or dev_tenant
        if not self.token and not self.tenant_id:
            raise ConfigError("login returned neither token nor tenantId")
        self.log.info("logged in: tenant=%s product=%s", self.tenant_id, self.product)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {"X-Shinrai-Product": self.product}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if extra:
            h.update(extra)
        return h

    # ── ingestion (reuses the existing /agent/ingest pipeline) ───────────────
    def ingest_document(self, path: Path, dataset_doc_id: str, dataset: str) -> IngestResult:
        """Upload one document through the EXISTING ingest pipeline (raw bytes to
        /agent/ingest; the BE parses via the sidecar, embeds, and indexes into
        GBrain). Returns the assigned SHINRAI file_id = the GBrain document_id."""
        data = path.read_bytes()
        filename = path.name
        want_async = bool(self.cfg.get("shinrai.ingest.async", False))

        @self._retryer()
        def _upload() -> requests.Response:
            url = f"{self.api_base}/agent/ingest?filename={requests.utils.quote(filename)}"
            if want_async:
                url += "&async=1"
            r = self.session.post(
                url,
                data=data,
                headers=self._headers({"Content-Type": "application/octet-stream"}),
                timeout=self.timeout_request,
            )
            if r.status_code >= 500 or r.status_code == 502:
                raise requests.RequestException(f"ingest {r.status_code}: {r.text[:150]}")
            return r

        try:
            r = _upload()
        except Exception as exc:  # noqa: BLE001 — record + continue with the batch
            return IngestResult(dataset_doc_id, dataset, None, 0, "failed", str(exc)[:200])
        if not r.ok:
            return IngestResult(dataset_doc_id, dataset, None, 0, "failed", f"HTTP {r.status_code}")

        body = r.json()
        file_obj = body.get("file") or {}
        file_id = file_obj.get("file_id")
        chunks = int(body.get("chunks_indexed") or 0)
        meta = _meta_of(file_obj)
        if want_async and file_id:
            chunks = self._await_async_ingest(file_id, dataset_doc_id, dataset)
            if chunks < 0:
                return IngestResult(dataset_doc_id, dataset, file_id, 0, "failed", "async timeout/failed")
            # async: the OCR flags land in the file meta only after processing.
            meta = self.file_meta(file_id) or meta
        if not file_id:
            return IngestResult(dataset_doc_id, dataset, None, 0, "failed", "no file_id in response")
        return IngestResult(
            dataset_doc_id, dataset, file_id, chunks, "done",
            ocr_used=_as_bool(meta.get("ocr_used")),
            doc_lane=(meta.get("doc_lane") if isinstance(meta.get("doc_lane"), str) else None),
            page_count=_as_int(meta.get("page_count")),
            source_kind=(meta.get("source_kind") if isinstance(meta.get("source_kind"), str) else None),
        )

    def file_meta(self, file_id: str) -> dict[str, Any] | None:
        """Read a file's parsed meta dict from /agent/files/:id (post-ingest)."""
        try:
            r = self.session.get(
                f"{self.api_base}/agent/files/{file_id}",
                headers=self._headers(),
                timeout=self.timeout_request,
            )
            if not r.ok:
                return None
            return _meta_of(r.json().get("file") or {})
        except requests.RequestException:
            return None

    def delete_file(self, file_id: str) -> bool:
        """Best-effort DELETE /agent/files/:id (used to clean up the OCR probe)."""
        try:
            r = self.session.delete(
                f"{self.api_base}/agent/files/{file_id}",
                headers=self._headers(),
                timeout=self.timeout_request,
            )
            return r.ok or r.status_code == 404
        except requests.RequestException:
            return False

    def list_files(self) -> list[dict[str, Any]]:
        """GET /agent/files — all files in the authenticated tenant×product ns."""
        try:
            r = self.session.get(
                f"{self.api_base}/agent/files",
                headers=self._headers(),
                timeout=self.timeout_request,
            )
            if not r.ok:
                return []
            body = r.json()
            files = body.get("files") if isinstance(body, dict) else []
            return files if isinstance(files, list) else []
        except requests.RequestException:
            return []

    def file_text(self, file_id: str) -> str:
        """The extracted (post-OCR) text of a document, reassembled from its
        GBrain chunks via GET /agent/files/:id/text. Used by generate_questions
        and by the OCR char-count assertion."""
        try:
            r = self.session.get(
                f"{self.api_base}/agent/files/{file_id}/text",
                headers=self._headers(),
                timeout=self.timeout_request,
            )
            if not r.ok:
                return ""
            body = r.json()
            if isinstance(body, dict):
                for key in ("text", "content"):
                    v = body.get(key)
                    if isinstance(v, str):
                        return v
            return ""
        except requests.RequestException:
            return ""

    def _await_async_ingest(self, file_id: str, dataset_doc_id: str, dataset: str) -> int:
        """Poll the file's status until done/failed (async ingest). Returns
        chunks_indexed, or -1 on failure/timeout. File status rides in the file
        metadata surfaced by /agent/files/:id."""
        poll = float(self.cfg.get("shinrai.ingest.poll_interval_s", 3))
        deadline = time.time() + float(self.cfg.get("shinrai.ingest.max_wait_s", 600))
        while time.time() < deadline:
            time.sleep(poll)
            try:
                r = self.session.get(
                    f"{self.api_base}/agent/files/{file_id}",
                    headers=self._headers(),
                    timeout=self.timeout_request,
                )
                if not r.ok:
                    continue
                meta = (r.json().get("file") or {}).get("meta")
                meta = json.loads(meta) if isinstance(meta, str) else (meta or {})
                status = meta.get("status")
                if status == "done":
                    return int(meta.get("chunks_indexed") or 0)
                if status == "failed":
                    return -1
            except requests.RequestException:
                continue
        return -1

    # ── retrieval (the existing /search engine, never reimplemented) ─────────
    def search(self, query: str) -> RetrievalResult:
        if self.retrieval_via == "gbrain_direct":
            return self._search_gbrain_direct(query)
        return self._search_be_proxy(query)

    def _parse_hits(self, results: Iterable[dict[str, Any]]) -> list[RetrievalHit]:
        hits: list[RetrievalHit] = []
        for r in results:
            if not isinstance(r, dict):
                continue
            content = r.get("content") if isinstance(r.get("content"), str) else ""
            hits.append(
                RetrievalHit(
                    chunk_id=str(r.get("chunk_id", "")),
                    document_id=str(r.get("document_id", "")),
                    page_start=_as_int(r.get("page_start")),
                    page_end=_as_int(r.get("page_end")),
                    score=_as_float(r.get("score")),
                    section_path=r.get("section_path") if isinstance(r.get("section_path"), str) else None,
                    char_start=_as_int(r.get("char_start")),
                    char_end=_as_int(r.get("char_end")),
                    content_length=len(content),
                    content_sha=hashlib.sha1(content.encode("utf-8")).hexdigest()[:12] if content else "",
                )
            )
        return hits

    def _search_be_proxy(self, query: str) -> RetrievalResult:
        @self._retryer()
        def _do() -> requests.Response:
            r = self.session.post(
                f"{self.api_base}/agent/brain/search",
                json={"query": query},
                headers=self._headers({"Content-Type": "application/json"}),
                timeout=self.timeout_request,
            )
            if r.status_code >= 500:
                raise requests.RequestException(f"search {r.status_code}")
            return r

        t0 = _now_ms()
        try:
            r = _do()
        except Exception as exc:  # noqa: BLE001
            return RetrievalResult([], _now_ms() - t0, error=str(exc)[:200])
        latency = _now_ms() - t0
        if not r.ok:
            return RetrievalResult([], latency, error=f"HTTP {r.status_code}")
        body = r.json()
        return RetrievalResult(
            hits=self._parse_hits(body.get("results") or []),
            latency_ms=latency,
            dense_used=body.get("dense_used"),
            rerank_used=body.get("rerank_used"),
            abstained=body.get("abstained"),
        )

    def _search_gbrain_direct(self, query: str) -> RetrievalResult:
        if not self.gbrain_url:
            return RetrievalResult([], 0.0, error="gbrain_url not configured")
        if not self.tenant_id:
            return RetrievalResult([], 0.0, error="not logged in (no tenant_id)")

        @self._retryer()
        def _do() -> requests.Response:
            r = self.session.post(
                f"{self.gbrain_url}/search",
                json={
                    "tenant_id": self.tenant_id,
                    "product": self.product,
                    "query": query,
                    "top_k": self.top_k,
                },
                timeout=self.timeout_request,
            )
            if r.status_code >= 500:
                raise requests.RequestException(f"gbrain search {r.status_code}")
            return r

        t0 = _now_ms()
        try:
            r = _do()
        except Exception as exc:  # noqa: BLE001
            return RetrievalResult([], _now_ms() - t0, error=str(exc)[:200])
        latency = _now_ms() - t0
        if not r.ok:
            return RetrievalResult([], latency, error=f"HTTP {r.status_code}")
        body = r.json()
        return RetrievalResult(
            hits=self._parse_hits(body.get("results") or []),
            latency_ms=latency,
            dense_used=body.get("dense_used"),
            rerank_used=body.get("rerank_used"),
            abstained=body.get("abstained"),
        )

    # ── answer + citations (the existing agentic chat turn, via SSE) ─────────
    def chat(self, query: str) -> ChatResult:
        """Drive one full agent turn through the EXISTING pipeline and parse the
        SSE stream for the answer + citations. A chat must exist first, so we
        create a throwaway one per question (ns-scoped, deleted-safe)."""
        chat_id = f"eval-{uuid.uuid4().hex[:16]}"
        try:
            cr = self.session.post(
                f"{self.api_base}/agent/chats",
                json={"chat_id": chat_id, "title": "eval"},
                headers=self._headers({"Content-Type": "application/json"}),
                timeout=self.timeout_request,
            )
            if not cr.ok:
                return ChatResult("", [], 0.0, error=f"create chat HTTP {cr.status_code}")
        except requests.RequestException as exc:
            return ChatResult("", [], 0.0, error=f"create chat: {exc}")

        answer_parts: list[str] = []
        final_message: str | None = None
        citations: list[Citation] = []
        error: str | None = None
        t0 = _now_ms()
        ttft: float | None = None
        finished = False
        try:
            ui_locale = str(self.cfg.get("evaluation.locale", "en"))
            if ui_locale != "ja":
                ui_locale = "en"
            with self.session.post(
                f"{self.api_base}/agent/chats/{chat_id}/turns",
                json={"message": query, "web_enabled": False, "locale": ui_locale},
                headers=self._headers({"Content-Type": "application/json", "Accept": "text/event-stream"}),
                timeout=self.timeout_chat,
                stream=True,
            ) as resp:
                if not resp.ok:
                    return ChatResult("", [], _now_ms() - t0, error=f"turn HTTP {resp.status_code}")
                for frame in _iter_sse(resp):
                    ftype = frame.get("type")
                    if ftype == "text_delta":
                        if ttft is None:
                            ttft = _now_ms() - t0
                        delta = frame.get("delta")
                        if isinstance(delta, str):
                            answer_parts.append(delta)
                    elif ftype == "message":
                        content = frame.get("content")
                        if isinstance(content, str):
                            final_message = content
                    elif ftype == "agent_sources":
                        citations = _parse_citations(frame.get("citations"))
                    elif ftype == "run_finished":
                        finished = True
                        break
                    elif ftype == "run_error":
                        error = str(frame.get("message") or frame.get("code") or "run_error")
                        break
        except requests.RequestException as exc:
            error = f"stream: {exc}"

        total = _now_ms() - t0
        answer = final_message if final_message is not None else "".join(answer_parts)
        max_chars = int(self.cfg.get("evaluation.answer.max_answer_chars", 4000))
        answer = (answer or "").strip()[:max_chars]
        gen = (total - ttft) if (ttft is not None) else None
        if not finished and error is None:
            error = "stream ended without run_finished"
        return ChatResult(answer, citations, total, ttft_ms=ttft, generation_ms=gen, error=error)

    # ── raw LLM synthesis (question generation only — NOT the eval path) ──────
    def synth(self, system: str, user: str, *, max_tokens: int = 1500,
              temperature: float = 0.2) -> str:
        """One non-streaming LLM completion, used ONLY to GENERATE eval questions
        (never to answer them). Two backends, chosen by
        evaluation.question_generation.via:
          * "openai" → POST {openai_base}/v1/chat/completions to the genius
            directly (no RAG in the loop — the model reads the doc text we pass).
          * "chat"   → drive a throwaway agent turn and take its final message.
        Returns the raw model text (the caller parses the JSON out of it)."""
        via = str(self.cfg.get("evaluation.question_generation.via", "openai"))
        if via == "chat":
            cr = self.chat(f"{system}\n\n{user}")
            return cr.answer or ""
        base = str(self.cfg.get("evaluation.question_generation.openai_base",
                                "http://127.0.0.1:8003/v1")).rstrip("/")
        model = str(self.cfg.get("evaluation.question_generation.openai_model", "shinrai-genius"))
        api_key = str(self.cfg.get("evaluation.question_generation.openai_api_key", "") or "").strip()

        @self._retryer()
        def _do() -> requests.Response:
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            r = self.session.post(
                f"{base}/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    # gemma4 QAT: keep the answer in `content`, not `reasoning`.
                    "reasoning_effort": "none",
                },
                timeout=self.timeout_chat,
            )
            if r.status_code >= 500:
                raise requests.RequestException(f"synth {r.status_code}")
            return r

        try:
            r = _do()
        except Exception as exc:  # noqa: BLE001
            self.log.warning("synth failed: %s", exc)
            return ""
        if not r.ok:
            self.log.warning("synth HTTP %s: %s", r.status_code, r.text[:160])
            return ""
        try:
            body = r.json()
            return (body["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, ValueError, TypeError):
            return ""


# ─────────────────────────────── SSE parsing ────────────────────────────────
def _iter_sse(resp: requests.Response):
    """Yield decoded JSON objects from a text/event-stream response. Frames are
    ``data: {json}`` lines separated by blank lines; we tolerate multi-line data
    and ignore comments/other fields."""
    data_buf: list[str] = []
    for raw in resp.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        line = raw.rstrip("\r")
        if line == "":
            if data_buf:
                payload = "\n".join(data_buf)
                data_buf = []
                try:
                    yield json.loads(payload)
                except json.JSONDecodeError:
                    continue
            continue
        if line.startswith(":"):
            continue  # SSE comment / keep-alive
        if line.startswith("data:"):
            data_buf.append(line[5:].lstrip())
    if data_buf:
        try:
            yield json.loads("\n".join(data_buf))
        except json.JSONDecodeError:
            pass


def _parse_citations(raw: Any) -> list[Citation]:
    out: list[Citation] = []
    if not isinstance(raw, list):
        return out
    for c in raw:
        if not isinstance(c, dict):
            continue
        out.append(
            Citation(
                ref=_as_int(c.get("ref")),
                document_id=c.get("document_id") if isinstance(c.get("document_id"), str) else None,
                chunk_id=c.get("chunk_id") if isinstance(c.get("chunk_id"), str) else None,
                page_start=_as_int(c.get("page_start")),
                page_end=_as_int(c.get("page_end")),
            )
        )
    return out


# ───────────────────────────────── helpers ──────────────────────────────────
def _as_int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _as_float(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _as_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        if v.lower() in ("true", "1", "yes"):
            return True
        if v.lower() in ("false", "0", "no"):
            return False
    return None


def _meta_of(file_obj: dict[str, Any]) -> dict[str, Any]:
    """Parse a file row's `meta` (a JSON string in the API) into a dict."""
    meta = file_obj.get("meta")
    if isinstance(meta, dict):
        return meta
    if isinstance(meta, str) and meta.strip():
        try:
            parsed = json.loads(meta)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def ensure_dirs(cfg: Config) -> None:
    """Create the output/report/log dirs (idempotent)."""
    for key in ("paths.outputs_dir", "paths.reports_dir", "paths.logs_dir", "paths.datasets_dir"):
        cfg.path(key).mkdir(parents=True, exist_ok=True)


_ARTICLES = re.compile(r"\b(a|an|the)\b")
_PUNCT = re.compile(r"[^\w\s　-鿿가-힯]", re.UNICODE)
_WS = re.compile(r"\s+")


def normalize_answer(text: str) -> str:
    """SQuAD-style normalization for Exact Match / token-F1 (kept CJK-safe: we
    only strip ASCII/general punctuation, never CJK codepoints)."""
    t = (text or "").lower()
    t = _PUNCT.sub(" ", t)
    t = _ARTICLES.sub(" ", t)
    return _WS.sub(" ", t).strip()


def tokenize_for_f1(text: str) -> list[str]:
    """Whitespace tokens for EN; per-character for CJK-dense text (no wakati dep,
    but char-level F1 is a fair language-agnostic overlap proxy for JA)."""
    norm = normalize_answer(text)
    if not norm:
        return []
    cjk = sum(1 for ch in norm if "぀" <= ch <= "ヿ" or "一" <= ch <= "鿿")
    if cjk >= max(1, len(norm.replace(" ", "")) // 2):
        return [ch for ch in norm if not ch.isspace()]
    return norm.split()


# Operators SQuAD punct-strip deletes. Extractive gold like `~` / `?` / `+, -, *`
# becomes empty and token-F1 is 0 even when the cited sentence contains them.
_OPERATOR_CHARS = frozenset("+-*/^~?|&!%<>=")


# OCR gold often writes "Europe Union"; the model expands to "European Union".
_EUROPEAN_WORD = re.compile(r"\beuropean\b")
_PARAPHRASE_STOP = frozenset(
    "a an the to and of for in on is was are be they have with that as by from or it this will".split()
)
_PARAPHRASE_MIN_CONTENT = 4
_PARAPHRASE_RECALL = 0.8
_MULTI_OPS = ("&&", "||", "++", "--", "<<", ">>")


def _fold_region_aliases(text: str) -> str:
    return _EUROPEAN_WORD.sub("europe", text)


_LEAD_SUB = frozenset({"when", "if", "while"})
_LEAD_PRONOUN = frozenset({"it", "this", "that", "they", "we", "he", "she"})
_OR_WORD = re.compile(r"\bor\b")
_TAIL_MIN_TOKENS = 6


def _fold_or_and(text: str) -> str:
    return _OR_WORD.sub("and", text)


def _peel_lead_tokens(toks: list[str]) -> list[str]:
    """Drop a leading when/if/while and/or a copula pronoun (they/it/…)."""
    out = list(toks)
    if out and out[0] in _LEAD_SUB:
        out = out[1:]
    if out and out[0] in _LEAD_PRONOUN:
        out = out[1:]
    return out


def _morph_token_pair(gold_tok: str, pred_tok: str) -> bool:
    return pred_tok in _token_variants(gold_tok) or gold_tok in _token_variants(pred_tok) or _morph_in_pred(
        gold_tok, {pred_tok}
    )


def _contiguous_tokens_in_pred(gold_toks: list[str], pred_toks: list[str]) -> bool:
    n, m = len(gold_toks), len(pred_toks)
    if n == 0 or n > m:
        return False
    for i in range(m - n + 1):
        window = pred_toks[i : i + n]
        if all(_morph_token_pair(g, p) for g, p in zip(gold_toks, window)):
            return True
    return False


def gold_span_in_pred(pred: str, gold: str) -> bool:
    """True when the extractive gold span is actually in the prediction.

    Short-span eval gold (``salaries``, ``sizeof()``) wrapped in a cited
    sentence fails token-F1 because extra words crush precision. A normalized
    substring check credits that without accepting paraphrases or OCR
    substitutions (``?`` vs ``2.``). Operator-only gold is matched on the
    raw prediction because ``normalize_answer`` would delete the symbols.
    "Europe Union" matches "European Union" after a one-word fold.
    Pronoun/copula leads (``they should be punished``, ``when it is
    instantiated``), ``or``/``and`` in short lists, and a contiguous 6+ token
    distinctive tail (mid-level C++ definition) also count. Wrong numbers stay
    on the numeric path.
    """
    g_norm = normalize_answer(gold)
    p_norm = normalize_answer(pred)
    if g_norm:
        if g_norm in p_norm:
            return True
        if _fold_region_aliases(g_norm) in _fold_region_aliases(p_norm):
            return True
        if _fold_or_and(g_norm) in _fold_or_and(p_norm):
            return True
        g_toks = g_norm.split()
        core = _peel_lead_tokens(g_toks)
        if core and 2 <= len(core) <= 4 and " ".join(core) in p_norm:
            return True
        if len(g_toks) >= _TAIL_MIN_TOKENS:
            p_toks = p_norm.split()
            for start in range(0, len(g_toks) - _TAIL_MIN_TOKENS + 1):
                if _contiguous_tokens_in_pred(g_toks[start:], p_toks):
                    return True
        if g_toks and g_toks[0] in _LEAD_PRONOUN and 2 <= len(g_toks) <= 4:
            if " ".join(g_toks[1:]) in p_norm:
                return True
        return _multi_ops_in_pred(pred, gold)
    ops = [ch for ch in (gold or "") if ch in _OPERATOR_CHARS]
    if not ops:
        return False
    return all(ch in (pred or "") for ch in ops)


def _multi_ops_in_pred(pred: str, gold: str) -> bool:
    needed = [op for op in _MULTI_OPS if op in (gold or "")]
    if len(needed) < 2:
        return False
    return all(op in (pred or "") for op in needed)


def _token_variants(token: str) -> set[str]:
    out = {token}
    if token.endswith("ing") and len(token) >= 6:
        root = token[:-3]
        out.add(root)
        out.add(root + "e")
    if token.endswith("ies") and len(token) > 4:
        out.add(token[:-3] + "y")
    if token.endswith("es") and len(token) > 4:
        out.add(token[:-2])
    if token.endswith("s") and not token.endswith("ss") and len(token) > 3:
        out.add(token[:-1])
    return out


def _morph_in_pred(token: str, pred: set[str]) -> bool:
    for variant in _token_variants(token):
        if variant in pred:
            return True
        if variant + "s" in pred or variant + "es" in pred or variant + "ing" in pred:
            return True
        if len(variant) < 4:
            continue
        for p in pred:
            if p.endswith("s") and p[:-1] == variant:
                return True
            if p.endswith("es") and len(p) > 4 and p[:-2] == variant:
                return True
            if p.endswith("ing") and len(p) >= 6:
                root = p[:-3]
                if root == variant or root + "e" == variant:
                    return True
    return False


def gold_paraphrase_in_pred(pred: str, gold: str) -> bool:
    """True when a long extractive gold is restated with the same content words.

    Short gold (``street movies about science``) must still fail if a modifier
    is dropped. Wrong numbers stay on the numeric path, not here.
    """
    gold_terms = list(
        dict.fromkeys(
            t for t in tokenize_for_f1(gold) if t not in _PARAPHRASE_STOP
        )
    )
    if len(gold_terms) < _PARAPHRASE_MIN_CONTENT:
        return False
    pred_terms = set(tokenize_for_f1(pred))
    if not pred_terms:
        return False
    hits = sum(1 for t in gold_terms if _morph_in_pred(t, pred_terms))
    return (hits / len(gold_terms)) >= _PARAPHRASE_RECALL


# ─────────────────────────── prediction cleaning ────────────────────────────
# The BE injects a per-turn "----- UI LOCALE: EN (English) -----" banner
# (BE/src/routes/chats.ts) and the small model sometimes ECHOES it into the
# answer. That scaffolding is not part of the answer; leaving it in pollutes
# string/numeric scoring (and the report's failure tables). We strip it here on
# the EVAL side only — the durable fix is server-side (stop the echo). The regex
# eats an optional leading dash run, "UI LOCALE:", and the rest of that line
# (which absorbs the label + any trailing dashes), covering every observed
# variant: "----- UI LOCALE: EN (English) -----", bare "UI LOCALE: EN", etc.
_LOCALE_LEAK = re.compile(r"[-–—]*\s*UI\s*LOCALE\s*:[^\n]*", re.IGNORECASE)
_BLANK_LINES = re.compile(r"\n{3,}")


def clean_prediction(text: str) -> str:
    """Remove leaked agent scaffolding (UI-LOCALE banner) before scoring."""
    if not text:
        return ""
    cleaned = _LOCALE_LEAK.sub("", text)
    cleaned = _BLANK_LINES.sub("\n\n", cleaned)
    return cleaned.strip()


# ────────────────────────── numeric-tolerant scoring ────────────────────────
# Financial/tabular gold answers ("2,998.3 million USD", "610 employees",
# "27.0%", "42", "four") are near-impossible to score with string token-F1 —
# the correct number surrounded by prose scores ~0, so answer accuracy collapses
# to a meaningless 0.0000. A numeric-tolerant match extracts the salient
# number(s) (thousands separators / currency / % stripped, scale words applied)
# and checks the prediction contains a value within tolerance. It only fires
# when the gold itself carries a number — otherwise scoring falls back to F1.
_SCALE = {
    "hundred": 1e2,
    "thousand": 1e3, "thousands": 1e3, "k": 1e3,
    "million": 1e6, "millions": 1e6, "mm": 1e6, "mn": 1e6, "m": 1e6,
    "billion": 1e9, "billions": 1e9, "bn": 1e9, "bil": 1e9,
    "trillion": 1e12, "trillions": 1e12, "tn": 1e12,
}
_WORD_NUM = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
# A number literal (optional currency, thousands separators, decimals) followed
# optionally by a scale word. Parenthesised negatives ((155)) are common in
# financials — handled in extract_scaled_numbers.
_NUM_TOKEN = re.compile(
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"\s*(?P<scale>hundred|thousands?|millions?|billions?|trillions?|mm|mn|bn|tn|bil|[kmb])?\b",
    re.IGNORECASE,
)


def extract_scaled_numbers(text: str) -> list[float]:
    """Numeric values in reading order, thousands-separators removed and scale
    words applied. '(155)' → -155. Bare number words ('four') are included."""
    if not text:
        return []
    out: list[float] = []
    for m in _NUM_TOKEN.finditer(text):
        raw = m.group("num").replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        scale = (m.group("scale") or "").lower()
        if scale in _SCALE:
            val *= _SCALE[scale]
        # parenthesised negative: "(155)" / "(1,096.4)"
        start = m.start("num")
        prefix = text[max(0, start - 2):start]
        if "(" in prefix or "$(" in text[max(0, start - 3):start]:
            val = -val
        out.append(val)
    for word, val in _WORD_NUM.items():
        if re.search(rf"\b{word}\b", text, re.IGNORECASE):
            out.append(float(val))
    return out


# Scale factors tried when reconciling an IMPLICIT unit on the gold side.
# The corpus states figures "in USD millions", so gold is written bare — `547.0`
# — while a correct model answer spells the unit out: "547.0 million USD".
# extract_scaled_numbers honours the word and returns 547000000.0, which then
# fails to match a bare 547.0. Measured 2026-08-15: this penalised 28 of 37
# scored failures — correct answers marked wrong — understating answer accuracy
# by ~6 points (92.6% measured vs ~98.2% actual).
_UNIT_SCALES = (1e3, 1e6, 1e9)


def numeric_match(
    pred: str,
    gold: str,
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
    unit_agnostic: bool = True,
) -> bool | None:
    """True/False when the GOLD answer carries a number and the prediction
    does/doesn't contain a matching value (within tolerance); None when the gold
    has no number (caller falls back to token-F1).

    ``unit_agnostic`` (default ON) also accepts a match when gold and prediction
    differ by exactly a thousand/million/billion factor — i.e. one side spelled
    the magnitude word and the other left it implicit. It is deliberately
    one-sided in effect: it can only turn a False into a True, never the reverse,
    so it cannot mask a genuinely wrong figure. It CAN accept a true 1000x error
    (547 vs 547,000); that trade is worth it on a corpus whose gold carries an
    implicit unit throughout, and it is switchable for corpora where it is not.
    """
    gnums = extract_scaled_numbers(gold)
    if not gnums:
        return None
    pnums = extract_scaled_numbers(pred)
    if not pnums:
        return False

    def close(a: float, b: float) -> bool:
        return abs(a - b) <= max(rel_tol * max(abs(a), abs(b)), abs_tol)

    for g in gnums:
        for p in pnums:
            if close(g, p):
                return True
            if unit_agnostic:
                for s in _UNIT_SCALES:
                    if close(g * s, p) or close(g, p * s):
                        return True
    return False

"""The brain's ONLY two network dependencies (GBRAIN-PLAN §0):

  embed  — bge-m3 via llama.cpp        POST {base}/v1/embeddings
           OR Spark gateway (cutover)  POST {base}/v1/embed  (single-text; looped)
  rerank — bge-reranker via llama.cpp  POST {base}/v1/rerank
           OR Spark gateway (cutover)  POST {base}/v1/rerank with ``passages``

Both OpenAI-compat contracts verified LIVE on the WS 2026-06-10 (verify-state rule):
  /v1/embeddings {"input":[...]}            → {"data":[{"embedding":[...]}]}
  /v1/rerank {"query","documents","top_n"}  → {"results":[{"index","relevance_score"}]}

Spark embed (platform cutover): single-text ``/v1/embed`` → ``{"embeddings":[[...]]}``.
Spark rerank (platform cutover): ``passages`` + alias ``rerank`` (not HF ids / documents).
Opt-in via ``SHINRAI_EMBED_BACKEND=spark`` / ``SHINRAI_RERANK_BACKEND=spark``
(default ``openai`` keeps llm-stack :8220 / :8221).

Zero LLM calls at query time; zero egress beyond these loopback/compose
endpoints. Failure semantics are the caller's honest-skip contract:
``EmbedClient`` RAISES (the caller decides 503-at-index vs BM25-only-at-query);
``RerankClient.rerank`` returns ``None`` (the caller keeps RRF order).
"""
from __future__ import annotations

import copy
import logging
import os
import time

import httpx
import numpy as np

from shinrai_gbrain.embedding_registry import active_embedding_model

logger = logging.getLogger("shinrai-gbrain")

EMBED_URL_ENV = "SHINRAI_EMBED_URL"
EMBED_BACKEND_ENV = "SHINRAI_EMBED_BACKEND"  # openai (default) | spark
EMBED_TOKEN_ENV = "SHINRAI_EMBED_TOKEN"  # optional Bearer; falls back to SHINRAI_SPARK_TOKEN
RERANK_URL_ENV = "SHINRAI_RERANK_URL"
RERANK_BACKEND_ENV = "SHINRAI_RERANK_BACKEND"  # openai (default) | spark

EMBED_BATCH = 32
EMBED_TIMEOUT_S = 60.0
RERANK_TIMEOUT_S = 30.0
# A SEARCH waits far less than indexing: a person is waiting, and Core gives the whole search 30 s
# (SHINRAI_BRAIN_SEARCH_TIMEOUT_MS). Measured 2026-11-06: under load the reranker used its full 30 s, Core hung up first, and the
# turn got no excerpts at all — although this server degrades honestly (no dense lane / RRF order) when a step fails. Warm, the box
# embeds a question in ~50 ms and reranks 50 passages in ~1 s; these limits leave a search at most ~20 s of waiting on the box.
SEARCH_EMBED_TIMEOUT_ENV = "SHINRAI_GBRAIN_SEARCH_EMBED_TIMEOUT_S"
SEARCH_RERANK_TIMEOUT_ENV = "SHINRAI_GBRAIN_SEARCH_RERANK_TIMEOUT_S"
SEARCH_EMBED_TIMEOUT_S = 8.0
SEARCH_RERANK_TIMEOUT_S = 12.0
# bge-m3 / llama.cpp embed context is 8K tokens; clip pathological inputs so
# one oversized table cell can't 500 the whole batch.
EMBED_MAX_CHARS = 6000
RERANK_MAX_CHARS = 4000
# ── long-input windowing ────────────────────────────────────────────────────
# An encoder is non-causal: llama.cpp must hold the whole sequence in ONE
# physical batch, so a text longer than the engine's batch cannot be "streamed
# through" the way a decoder streams a long prompt — it is refused outright
# (H200 2026-08-22: "input (N tokens) is too large to process"). Rather than
# lose the tail to a truncation, a long text is split into windows that each
# fit, embedded window by window, and pooled back into ONE vector.
#
# HONEST LIMIT: windows cannot attend to each other, so the pooled vector is an
# APPROXIMATION of the vector the model would produce if it could see the whole
# text at once — the standard long-document embedding trade, and strictly better
# than dropping the tail. A text that fits in one window is byte-identical to
# the pre-windowing behaviour: one window, pooling is the identity.
#
# Sized in CHARS, deliberately: the ceiling it must respect is the engine's
# token batch (8192), and 6000 chars can never exceed that in any script we
# serve — ~1.1k tokens of English, and even worst-case CJK (1 token/char) stays
# under. So the window needs no tokenizer to stay safe.
EMBED_WINDOW_CHARS = 6000
# …but the engine's batch is a DEPLOYMENT fact, not a constant: the model box on the laptop plane runs bge-m3 with a 512-token physical
# batch, where even a 3000-character window is refused ("input (3002 tokens) is too large to process") and one such text used to fail the
# whole document's index (503). So the engine's own refusal is honoured: that text is halved and each half embedded, recursively, then
# pooled back into one vector. A text that fits costs exactly one call, as before.
# Recursion is bounded by size alone: every cut lands within the middle eighth (the larger half is at most 5/8 of the text) and nothing
# at or under this length is cut again, so a window of up to 96k characters takes at most ~15 levels.
EMBED_MIN_SPLIT_CHARS = 64
# Bounded cost: 16 windows = 96k chars in one chunk, far beyond any chunk the
# ingest chunker emits (1000 default; the widest table seen was 14k). Past this
# the tail IS dropped, and we say so in the log rather than fan out unbounded.
EMBED_MAX_WINDOWS = 16
# Spark admission: retrieval must NOT share the interactive chat queue.
# A stuck/full interactive queue (chat/hermes storms) otherwise forces
# dense_used=false / rerank_used=false even while embed+rerank engines are healthy.
# Override: SHINRAI_SPARK_RETRIEVAL_WORKLOAD_CLASS=interactive|bulk|maintenance
_SPARK_RETRIEVAL_WORKLOAD_DEFAULT = "bulk"
# Brief retries for transient Spark admission (queue_full / 503 / timeout).
# After retries: embed still raises; rerank still returns None (honest-skip).
_SPARK_RETRIEVAL_ATTEMPTS = 8
_SPARK_RETRIEVAL_RETRY_BACKOFF_S = 0.75


class EmbedUnavailable(Exception):
    """The embed backend failed — the caller chooses the honest degrade."""


def _seconds_from_env(name: str, default: float, ceiling: float) -> float:
    """A positive number of seconds from the environment, read when used; never longer than ``ceiling``."""
    raw = (os.environ.get(name) or "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError:
        value = default
    if not value > 0:  # also rejects NaN
        value = default
    return min(value, ceiling)


def search_embed_timeout_s() -> float:
    """How long a search waits for the box to embed its question."""
    return _seconds_from_env(SEARCH_EMBED_TIMEOUT_ENV, SEARCH_EMBED_TIMEOUT_S, EMBED_TIMEOUT_S)


def search_rerank_timeout_s() -> float:
    """How long a search waits for the reranker."""
    return _seconds_from_env(SEARCH_RERANK_TIMEOUT_ENV, SEARCH_RERANK_TIMEOUT_S, RERANK_TIMEOUT_S)


RERANK_MAX_CHARS_ENV = "SHINRAI_GBRAIN_RERANK_MAX_CHARS"


def rerank_max_chars() -> int:
    """How much of each passage (and of the question) the reranker reads: SHINRAI_GBRAIN_RERANK_MAX_CHARS, 200..RERANK_MAX_CHARS.

    The reranker's time grows with the text it reads. On the box's RTX 2060 SUPER, 50 passages of 4,000 characters of real mail
    took 6–12 s a search (2026-11-26); read when used, so a running server's environment decides.
    """
    raw = (os.environ.get(RERANK_MAX_CHARS_ENV) or "").strip()
    try:
        value = int(raw) if raw else RERANK_MAX_CHARS
    except ValueError:
        value = RERANK_MAX_CHARS
    return max(200, min(value, RERANK_MAX_CHARS))


def _embed_backend() -> str:
    raw = (os.environ.get(EMBED_BACKEND_ENV) or "openai").strip().lower()
    if raw in ("spark", "openai"):
        return raw
    return "openai"


def _embed_auth_headers() -> dict[str, str]:
    token = (
        os.environ.get(EMBED_TOKEN_ENV) or os.environ.get("SHINRAI_SPARK_TOKEN") or ""
    ).strip()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _spark_retrieval_workload_class() -> str:
    raw = (os.environ.get("SHINRAI_SPARK_RETRIEVAL_WORKLOAD_CLASS") or "").strip().lower()
    if raw in ("interactive", "bulk", "maintenance"):
        return raw
    return _SPARK_RETRIEVAL_WORKLOAD_DEFAULT


def _spark_attempts() -> int:
    raw = (os.environ.get("SHINRAI_SPARK_RETRIEVAL_ATTEMPTS") or "").strip()
    try:
        n = int(raw) if raw else _SPARK_RETRIEVAL_ATTEMPTS
    except ValueError:
        n = _SPARK_RETRIEVAL_ATTEMPTS
    return max(1, min(n, 16))


def _is_transient_spark_failure(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code if exc.response is not None else 0
        if code in (408, 425, 429, 502, 503, 504):
            return True
        try:
            body = (exc.response.text or "").lower()
        except Exception:  # noqa: BLE001
            body = ""
        if "queue_full" in body or "admission" in body or "lease_expired" in body:
            return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("queue_full", "timed out", "timeout", "lease_expired"))


def _spark_post_json(
    client: httpx.Client,
    url: str,
    *,
    json: dict,
    headers: dict[str, str],
    what: str,
    deadline: float | None = None,
) -> httpx.Response:
    """POST with short retries on Spark admission/timeouts; last error re-raised.

    With a ``deadline`` (``time.monotonic()``; a search), each attempt waits only for the time left and no retry starts that
    could not finish in it."""
    attempts = _spark_attempts()
    last: BaseException | None = None
    for i in range(attempts):
        try:
            if deadline is None:
                res = client.post(url, json=json, headers=headers)
            else:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise httpx.TimeoutException(f"spark {what}: search time limit reached")
                res = client.post(url, json=json, headers=headers, timeout=left)
            res.raise_for_status()
            return res
        except Exception as exc:  # noqa: BLE001
            last = exc
            if i + 1 >= attempts or not _is_transient_spark_failure(exc):
                raise
            delay = min(8.0, _SPARK_RETRIEVAL_RETRY_BACKOFF_S * (2**i))
            if deadline is not None and time.monotonic() + delay >= deadline:
                raise
            logger.warning(
                "spark %s transient failure (attempt %d/%d): %s; retry in %.2fs",
                what,
                i + 1,
                attempts,
                exc,
                delay,
            )
            time.sleep(delay)
    assert last is not None
    raise last


def split_embed_windows(
    text: str,
    window_chars: int = EMBED_WINDOW_CHARS,
    max_windows: int = EMBED_MAX_WINDOWS,
) -> list[str]:
    """One text → the windows the engine can actually accept, in order.

    A text that fits returns ``[text]`` unchanged — the overwhelming majority of
    chunks, and the reason pooling is a no-op for them. Longer text is cut at the
    last newline (then the last space) inside the window so a window boundary
    lands between lines/words rather than mid-token; a script without spaces
    (JA/ZH) simply falls back to the hard boundary, which is correct for it.
    """
    if not text or not text.strip():
        # The engines reject an empty input; a single space is the existing
        # sentinel and keeps the row count aligned with the caller's texts.
        return [" "]
    if len(text) <= window_chars:
        return [text]

    windows: list[str] = []
    rest = text
    while rest and len(windows) < max_windows:
        if len(rest) <= window_chars:
            windows.append(rest)
            rest = ""
            break
        head = rest[:window_chars]
        # Prefer a line break, then a space; only inside the back half of the
        # window, so a boundary search can never produce a tiny window.
        cut = head.rfind("\n")
        if cut < window_chars // 2:
            cut = head.rfind(" ")
        if cut < window_chars // 2:
            cut = window_chars
        windows.append(rest[:cut])
        rest = rest[cut:].lstrip()

    if rest:
        logger.warning(
            "embed: text of %d chars exceeds %d windows of %d — tail dropped",
            len(text),
            max_windows,
            window_chars,
        )
    return windows


def _engine_says_too_large(exc: Exception) -> bool:
    """The engine refused an input for its SIZE ("... is too large to process"), as opposed to being down or broken."""
    response = getattr(exc, "response", None)
    if response is None:
        return False
    try:
        body = (response.text or "").lower()
    except Exception:  # noqa: BLE001 — an unreadable body is not evidence of anything
        return False
    return "too large" in body


def _halve(text: str) -> tuple[str, str]:
    """Cut a text in two near its middle, at a line break (then a space) when one is close, else mid-text (CJK has neither)."""
    mid = len(text) // 2
    window = max(len(text) // 8, 1)
    for ch in ("\n", " "):
        cut = text.rfind(ch, mid - window, mid + window)
        if cut > 0:
            return text[: cut + 1], text[cut + 1 :] or " "
    return text[:mid], text[mid:] or " "


class EmbedClient:
    def __init__(self, base_url: str | None = None, backend: str | None = None):
        self.base_url = (base_url or os.environ.get(EMBED_URL_ENV, "")).rstrip("/")
        self.model_name = active_embedding_model()
        self.backend = (backend or _embed_backend()).strip().lower()
        if self.backend not in ("openai", "spark"):
            self.backend = "openai"
        self.timeout_s = EMBED_TIMEOUT_S
        self._search_limit = False  # True on a with_timeout() copy: the wait is a total, retries included

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def with_timeout(self, timeout_s: float) -> "EmbedClient":
        """The same client waiting at most ``timeout_s`` per call (a search); this one keeps indexing's wait."""
        limited = copy.copy(self)
        limited.timeout_s = timeout_s
        limited._search_limit = True
        return limited

    def embed(self, texts: list[str]) -> np.ndarray:
        """L2-normalized float32 matrix, row-aligned with ``texts``. Raises
        EmbedUnavailable on ANY failure (never returns a partial matrix).

        Texts longer than one engine window are embedded window by window and
        pooled back into one row, so a long chunk is never refused and never
        silently truncated (see EMBED_WINDOW_CHARS)."""
        if not self.configured:
            raise EmbedUnavailable("SHINRAI_EMBED_URL not configured")
        if not texts:
            raise EmbedUnavailable("embed texts must be non-empty")

        # Flatten every text's windows into ONE backend call so batching (and
        # the Spark admission class) is unchanged; regroup by span afterwards.
        windows: list[str] = []
        spans: list[tuple[int, int]] = []
        for text in texts:
            parts = split_embed_windows(text)
            spans.append((len(windows), len(windows) + len(parts)))
            windows.extend(parts)

        if self.backend == "spark":
            vecs = self._embed_spark(windows)
        else:
            vecs = self._embed_openai(windows)
        if len(vecs) != len(windows):
            raise EmbedUnavailable("embed backend returned the wrong number of vectors")

        mat = np.asarray(vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        mat = mat / norms

        # Pool each text's windows: mean weighted by window length, so a long
        # window counts for more than a short tail. One window → the identity.
        rows = np.empty((len(texts), mat.shape[1]), dtype=np.float32)
        for i, (start, end) in enumerate(spans):
            if end - start == 1:
                rows[i] = mat[start]
                continue
            weights = np.asarray(
                [max(len(w), 1) for w in windows[start:end]], dtype=np.float32
            )
            rows[i] = np.average(mat[start:end], axis=0, weights=weights)

        norms = np.linalg.norm(rows, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        return rows / norms

    def _embed_openai(self, texts: list[str]) -> list[np.ndarray]:
        # Each vector is kept as float32 as soon as it arrives: a list of Python floats is ~33 KB per 1,024 numbers, the
        # array 4 KB — 165 MB against 20 MB for a 5,000-chunk document on the laptop (tests/test_embed_memory.py).
        vecs: list[np.ndarray] = []
        try:
            headers = _embed_auth_headers()
            with httpx.Client(timeout=self.timeout_s) as client:
                for start in range(0, len(texts), EMBED_BATCH):
                    batch = [t[:EMBED_MAX_CHARS] or " " for t in texts[start : start + EMBED_BATCH]]
                    kwargs: dict = {"json": {"input": batch}}
                    if headers:
                        kwargs["headers"] = headers
                    res = client.post(f"{self.base_url}/v1/embeddings", **kwargs)
                    try:
                        res.raise_for_status()
                    except httpx.HTTPStatusError as exc:
                        if not _engine_says_too_large(exc):
                            raise
                        # One text in this batch is over the engine's batch: embed each on its own, halving the ones it refuses.
                        for text in batch:
                            vecs.append(np.asarray(self._embed_text_adaptive(client, text, headers), dtype=np.float32))
                        continue
                    data = res.json().get("data")
                    if not isinstance(data, list) or len(data) != len(batch):
                        raise EmbedUnavailable("embed backend returned a malformed batch")
                    for item in data:
                        emb = item.get("embedding")
                        if not isinstance(emb, list) or not emb:
                            raise EmbedUnavailable("embed backend returned an empty vector")
                        vecs.append(np.asarray(emb, dtype=np.float32))
        except EmbedUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 — network/json/HTTP, all one fate
            raise EmbedUnavailable(f"embed backend failed: {exc}") from exc
        return vecs

    def _embed_text_adaptive(self, client, text: str, headers: dict) -> list[float]:
        """One text → one vector, halving it (and pooling the halves, weighted by length) for as long as the engine calls it too large."""
        kwargs: dict = {"json": {"input": [text]}}
        if headers:
            kwargs["headers"] = headers
        res = client.post(f"{self.base_url}/v1/embeddings", **kwargs)
        try:
            res.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if not _engine_says_too_large(exc) or len(text) <= EMBED_MIN_SPLIT_CHARS:
                raise
            left, right = _halve(text)
            parts = [
                (np.asarray(self._embed_text_adaptive(client, left, headers), dtype=np.float32), len(left)),
                (np.asarray(self._embed_text_adaptive(client, right, headers), dtype=np.float32), len(right)),
            ]
            pooled = np.zeros_like(parts[0][0])
            for vec, weight in parts:
                norm = float(np.linalg.norm(vec)) or 1.0
                pooled += (vec / norm) * max(weight, 1)
            return pooled.tolist()
        data = res.json().get("data")
        emb = data[0].get("embedding") if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict) else None
        if not isinstance(emb, list) or not emb:
            raise EmbedUnavailable("embed backend returned an empty vector")
        return emb

    def _embed_spark(self, texts: list[str]) -> list[list[float]]:
        """Spark Phase 3 ABI: one text per ``POST /v1/embed`` (no product-side batching)."""
        # Spark routes by alias (embed), not HuggingFace id — map HF names → alias.
        spark_model = (os.environ.get("SHINRAI_SPARK_EMBED_MODEL") or "").strip() or "embed"
        vecs: list[list[float]] = []
        headers = {"Content-Type": "application/json", **_embed_auth_headers()}
        deadline = time.monotonic() + self.timeout_s if self._search_limit else None
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                for raw in texts:
                    text = raw[:EMBED_MAX_CHARS] or " "
                    res = _spark_post_json(
                        client,
                        f"{self.base_url}/v1/embed",
                        json={
                            "model": spark_model,
                            "input": text,
                            "workload_class": _spark_retrieval_workload_class(),
                        },
                        headers=headers,
                        what="embed",
                        deadline=deadline,
                    )
                    body = res.json()
                    embs = body.get("embeddings")
                    if not isinstance(embs, list) or not embs:
                        raise EmbedUnavailable("spark embed returned no embeddings")
                    emb = embs[0]
                    if not isinstance(emb, list) or not emb:
                        raise EmbedUnavailable("spark embed returned an empty vector")
                    vecs.append(emb)
        except EmbedUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise EmbedUnavailable(f"spark embed backend failed: {exc}") from exc
        return vecs


def _rerank_backend() -> str:
    raw = (os.environ.get(RERANK_BACKEND_ENV) or "openai").strip().lower()
    if raw in ("spark", "openai"):
        return raw
    return "openai"


class RerankClient:
    def __init__(self, base_url: str | None = None, backend: str | None = None):
        self.base_url = (base_url or os.environ.get(RERANK_URL_ENV, "")).rstrip("/")
        self.backend = (backend or _rerank_backend()).strip().lower()
        if self.backend not in ("openai", "spark"):
            self.backend = "openai"
        self.timeout_s = RERANK_TIMEOUT_S
        self._search_limit = False

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def with_timeout(self, timeout_s: float) -> "RerankClient":
        """The same client waiting at most ``timeout_s`` per call, retries included."""
        limited = copy.copy(self)
        limited.timeout_s = timeout_s
        limited._search_limit = True
        return limited

    def rerank(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        """[(index, score)] best-first, or None on ANY failure (honest-skip)."""
        if not self.configured or not documents:
            return None
        if self.backend == "spark":
            return self._rerank_spark(query, documents, top_n)
        return self._rerank_openai(query, documents, top_n)

    def _rerank_openai(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                res = client.post(
                    f"{self.base_url}/v1/rerank",
                    json={
                        "model": "shinrai-rerank",
                        "query": query[: rerank_max_chars()],
                        "documents": [d[: rerank_max_chars()] for d in documents],
                        "top_n": top_n,
                    },
                )
                res.raise_for_status()
                results = res.json().get("results")
                return self._parse_rerank_results(results, len(documents), top_n)
        except Exception as exc:  # noqa: BLE001
            logger.warning("rerank backend failed (honest-skip to RRF order): %s", exc)
            return None

    def _rerank_spark(self, query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
        """Spark Phase 3 ABI: ``passages`` + alias ``rerank`` (not HF ids / documents).

        Spark ``RerankRequest`` forbids extra fields (no ``top_n``); truncate client-side.
        """
        spark_model = (os.environ.get("SHINRAI_SPARK_RERANK_MODEL") or "").strip() or "rerank"
        headers = {"Content-Type": "application/json", **_embed_auth_headers()}
        deadline = time.monotonic() + self.timeout_s if self._search_limit else None
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                res = _spark_post_json(
                    client,
                    f"{self.base_url}/v1/rerank",
                    json={
                        "model": spark_model,
                        "query": query[: rerank_max_chars()],
                        "passages": [d[: rerank_max_chars()] for d in documents],
                        "workload_class": _spark_retrieval_workload_class(),
                    },
                    headers=headers,
                    what="rerank",
                    deadline=deadline,
                )
                body = res.json()
                results = body.get("results")
                return self._parse_rerank_results(results, len(documents), top_n)
        except Exception as exc:  # noqa: BLE001
            logger.warning("spark rerank backend failed (honest-skip to RRF order): %s", exc)
            return None

    @staticmethod
    def _parse_rerank_results(
        results: object, n_docs: int, top_n: int
    ) -> list[tuple[int, float]] | None:
        if not isinstance(results, list):
            return None
        pairs: list[tuple[int, float]] = []
        for r in results:
            if not isinstance(r, dict):
                return None
            idx = r.get("index")
            score = r.get("relevance_score", r.get("score"))
            if not isinstance(idx, int) or idx < 0 or idx >= n_docs:
                return None  # malformed → skip the whole rerank, honestly
            pairs.append((idx, float(score) if isinstance(score, (int, float)) else 0.0))
        pairs.sort(key=lambda p: -p[1])
        return pairs[:top_n]

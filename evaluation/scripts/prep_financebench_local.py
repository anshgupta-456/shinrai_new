"""prep_financebench_local.py — build questions.csv + fetch the real SEC filing
PDFs for FinanceBench WITHOUT HuggingFace (the HF dataset has no loadable split).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Source of truth = the FinanceBench GitHub repo (patronus-ai/financebench):
  * data/financebench_open_source.jsonl  — 150 expert QA rows (question, answer,
    doc_name, evidence page).
  * pdfs/<doc_name>.pdf                   — the real filing PDFs (big, multi-page).

Outputs (framework-native, so ingest/run/metrics/report are UNCHANGED):
  * datasets_fb/financebench/documents/<doc_id>.pdf   (real PDF; .txt evidence
    fallback only when a PDF can't be fetched)
  * evaluation/questions.csv                          (common schema)

This is purely additive: it replaces the HF download+prepare steps for the
financebench dataset and writes the exact same artifacts the framework expects.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare_dataset import safe_id  # noqa: E402
from utils import Question, load_config, setup_logging, write_questions_csv  # noqa: E402  (write imported below)
from prepare_dataset import write_questions_csv  # noqa: E402

RAW = "https://raw.githubusercontent.com/patronus-ai/financebench/main"
TREE = "https://api.github.com/repos/patronus-ai/financebench/git/trees/main?recursive=1"
UA = {"User-Agent": "shinrai-eval"}


def _norm(s: str) -> str:
    return s.lower().replace("-", "").replace("_", "").replace(".pdf", "")


def main() -> int:
    cfg = load_config()
    log = setup_logging(cfg, "prep_financebench_local")
    ds_dir = cfg.path("paths.datasets_dir") / "financebench"
    docs_dir = ds_dir / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    jsonl = ds_dir / "hf" / "financebench_open_source.jsonl"
    if not jsonl.exists():
        log.info("fetching JSONL …")
        jsonl.parent.mkdir(parents=True, exist_ok=True)
        jsonl.write_bytes(requests.get(f"{RAW}/data/financebench_open_source.jsonl", headers=UA, timeout=60).content)

    rows = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    log.info("loaded %d QA rows", len(rows))

    # Build questions + collect per-doc evidence (for the .txt fallback).
    questions: list[Question] = []
    evidence_by_doc: dict[str, list[str]] = {}
    docname_by_id: dict[str, str] = {}
    for i, r in enumerate(rows):
        doc_name = str(r.get("doc_name") or f"doc_{i}")
        doc_id = safe_id(doc_name)
        docname_by_id[doc_id] = doc_name
        page = ""
        ev = r.get("evidence") or []
        if isinstance(ev, list):
            for e in ev:
                if isinstance(e, dict):
                    t = e.get("evidence_text") or e.get("evidence_text_full_page")
                    if isinstance(t, str) and t.strip():
                        evidence_by_doc.setdefault(doc_id, []).append(t.strip())
                    if page == "":
                        page = str(e.get("evidence_page_num") or e.get("page_number") or "")
        q = str(r.get("question") or "").strip()
        if not q:
            continue
        questions.append(Question(
            question_id=str(r.get("financebench_id") or f"fb_{i}"),
            document=doc_id,
            question=q,
            expected_answer=str(r.get("answer") or "").strip(),
            dataset="financebench",
            language="en",
            page=str(page),
            metadata={"relevant_doc_ids": [doc_id], "doc_name": doc_name,
                      "company": r.get("company"), "question_type": r.get("question_type")},
        ))

    doc_ids = sorted(docname_by_id)
    log.info("%d questions across %d unique documents", len(questions), len(doc_ids))

    # Map doc_name -> actual repo pdf path (tolerate -/_/case mismatches).
    log.info("fetching repo pdf manifest …")
    tree = requests.get(TREE, headers=UA, timeout=60).json()["tree"]
    repo_pdfs = {node["path"].split("/")[-1]: node["path"] for node in tree if node["path"].startswith("pdfs/") and node["path"].endswith(".pdf")}
    norm_lookup = {_norm(name): path for name, path in repo_pdfs.items()}

    def fetch(doc_id: str) -> tuple[str, str, int]:
        doc_name = docname_by_id[doc_id]
        out = docs_dir / f"{doc_id}.pdf"
        if out.exists() and out.stat().st_size > 2000:
            return (doc_id, "cached", out.stat().st_size)
        # try exact, then normalized match against the repo listing
        candidates = [f"pdfs/{doc_name}.pdf"]
        nm = norm_lookup.get(_norm(doc_name))
        if nm and nm not in candidates:
            candidates.append(nm)
        for path in candidates:
            try:
                resp = requests.get(f"{RAW}/{path}", headers=UA, timeout=120)
                if resp.ok and resp.content[:4] == b"%PDF":
                    out.write_bytes(resp.content)
                    return (doc_id, "pdf", len(resp.content))
            except requests.RequestException:
                continue
        # fallback: evidence text
        snippets = list(dict.fromkeys(evidence_by_doc.get(doc_id, [])))
        body = "\n\n".join(snippets) or f"(no evidence for {doc_id})"
        (docs_dir / f"{doc_id}.txt").write_text(f"# {doc_name}\n\n{body}\n", encoding="utf-8")
        return (doc_id, "txt_fallback", len(body))

    n_pdf = n_txt = 0
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for doc_id, kind, size in pool.map(fetch, doc_ids):
            if kind in ("pdf", "cached"):
                n_pdf += 1
            else:
                n_txt += 1
                log.warning("no PDF for %s (%s) — evidence-text fallback", doc_id, docname_by_id[doc_id])
    log.info("documents ready: %d real PDFs, %d evidence-text fallbacks", n_pdf, n_txt)

    write_questions_csv(cfg, questions, log)
    log.info("DONE — questions.csv + %d documents in %s", n_pdf + n_txt, docs_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())

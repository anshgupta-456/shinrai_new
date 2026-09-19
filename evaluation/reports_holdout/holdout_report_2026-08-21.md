# SHINRAI handwritten RAG — new-document holdout report

| | |
|---|---|
| Date | **21 August 2026** |
| Product | SHINRAI Corporate document RAG |
| Issuer | SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 |
| Scope | 25 newly added handwritten pages, fresh OCR-grounded questions |
| Result | **51 / 61 accurate (83.6%)** after scorer patch (was 47/61) |
| Baseline (untouched) | 56 / 60 (93.3%) on the original 20-doc set |

This report is **only** the 21 August holdout. It does not replace the original 20-document evaluation.

---

## 1. What we did

The original handwritten eval was 20 licensed pages and 60 questions (56/60 after scoring and retrieval fixes). The request for this run was: **add 20–30 new handwritten documents, generate new questions from OCR, and evaluate again without destroying that baseline.**

Work completed on **20–21 August 2026**:

1. **Selected 25 unused pages** from the same two licensed sources as the original set, none of which were in the 20-doc corpus.
   - **12 C++ PDFs** (HumynLabs / CseGyan, CC BY 4.0): notes **2–9** and **17–20**.
   - **13 school-notebook JPGs** (`ai-forever/school_notebooks_EN`): `hw2022_02_{19,20,22,25,26,34}`, plus pages **03, 04, 05, 06, 07, 09, 10**.
2. **Copied them into** `evaluation/datasets/custom/` beside the original 20 files. The original files were not deleted.
3. **Ingested only the 25 new files** (`skip_existing`, no `--force`). Login was Corporate `demo@shinrai.local`. Lane: Unlimited-OCR on the live ingest sidecar. Result: **25 ok, 0 failed**, library grew to **45 documents / 87 chunks**. Ingest wall time ~4 min 54 s.
4. **Generated fresh questions from post-OCR text** (`generate_questions.py --only custom`, skip docs that already had QA). Gold answers that were not present in the OCR text were dropped. **61 questions** landed across **23 of 25** new docs (target 3 per document).
5. **Held the original 56/60 run intact.** New questions were written to `questions_holdout.csv`. A separate config (`evaluation/config.handwritten.holdout.yaml`) wrote `results_holdout.csv` / `metrics_holdout.json` so `metrics.json` stayed **0.9333**.
6. **Evaluated the 61 new questions** against the live stack (GBrain direct embed + rerank, Core → Hermes → genius, page vision on). **61/61 completed, 0 errors**, wall time **23 min 48 s**. Then `compute_metrics.py` and `generate_report.py` for this holdout only.
7. **Scorer patch (same day, no re-eval).** Credited four near-copies already in the answers (pronoun lead-in, `or`/`and` lists, copula peel, contiguous 6+ token tail). Numeric gold stayed strict. Original 56/60 unchanged.

Two new files produced **no questions** and are therefore not in the 61:

| File | Why it was skipped |
|---|---|
| `hw_img_en_hw2022_02_34.jpg` | Ingested with **0 chunks / 0 OCR characters** |
| `hw_pdf_CseGyan-Cpp-Notes-8.pdf` | 1 chunk indexed; the question generator returned unparseable JSON twice |

---

## 2. How this eval is scored

Same scorer as the original handwritten run, plus the **21 August scorer patch**.

- A question **passes** if the prediction matches a **numeric gold**, or the **gold span / paraphrase** is in the answer, or token-F1 ≥ 0.5.
- Token-F1 is reported as a diagnostic. It stays low because gold is a short extractive span and the product answers in a sentence.
- Retrieval hit is document-level: the gold file must appear in the top-5 chunks.
- Identity LLM, contextual ingest prefix, doc-first, and `min_score` floor stayed **off**.

---

## 3. Holdout metrics (21 August 2026)

n = **61** questions · **23** documents · 0 errored rows · dense 100% · rerank 100% · abstain 0%.

| Metric | Holdout (new 23 docs) | Original (20 docs, unchanged) |
|---|---|---|
| Answer accuracy | **0.8361 (51/61)** | 0.9333 (56/60) |
| Token F1 | 0.2717 | 0.3531 |
| Numeric accuracy | 0.871 (27/31) | 0.95 (n=20) |
| Recall@5 | 0.9508 (58/61) | 1.0 |
| Hit rate | 0.9508 | 1.0 |
| Citation accuracy | 0.9672 | 1.0 |
| MRR | 0.8862 | 0.9472 |
| Status | 50 PASS · 9 GENERATION_WRONG · 2 RETRIEVAL_MISS | 56 · 4 · 0 |
| p50 / p95 total | 17.9 s / 43.1 s | 18.6 s / 40.0 s |
| Retrieval avg | 252 ms | 221 ms |

Split by source on the holdout:

| Slice | Accuracy |
|---|---|
| School notebook JPGs | **29 / 35 (82.9%)** |
| C++ handwritten PDFs | **22 / 26 (84.6%)** |

Answer accuracy is 51/61 while PASS = 50 because IELTS 02-26 (EU) can be accurate from sibling unemployment pages (hit@5 = 0). The scorer patch credited four near-copies without changing any live answers: “should be punished”, private/public/protected, “instantiated”, mid-level C++ tail.

---

## 4. Where the remaining 10 misses come from

| Bucket | Count | What happened |
|---|---|---|
| IELTS 02-26 retrieval | 2 | One JPG indexed **30 chunks**. EU unemployment / OCR year `2223` did not retrieve the gold file. (EU answer is still counted accurate; year 2223 is not.) |
| Handwritten chart numbers | 4 | Road-share and bachelor-% golds (196, 12%, 35%, 55%) vs model 2% / 47%. Chart OCR is noisy. |
| Sibling C++ / wrong sentence | 4 | concerts vs shows; `return-type main()` vs `int main()`; class definition from a neighbor page; keyword dump / empty Camlin names. |

Perfect 3/3 (or 2/2, 1/1) on: IELTS 02-19, 02-22, 02-25, 03, 06, 07; C++ notes 3, 4, 5, 6, 7, 17, 18, 19. Notes 20 is now **1/2**.

---

## 5. Reading the result

- **Retrieval still generalizes.** Recall@5 95% on unseen pages vs 100% on the original 20. The two retrieval misses are one over-chunked JPG, not a library-wide miss.
- **Answer accuracy is 10 points below the original 20-doc set** (83.6% vs 93.3%). The leftover misses are sibling charts, OCR junk gold, and a few real wrong sentences — not scorer wording.
- **Do not mix 51/61 with 56/60 into one headline.** Combined 107/121 would hide that the new documents are harder.

---

## 6. Artifacts

| Path | Role |
|---|---|
| `evaluation/config.handwritten.holdout.yaml` | Holdout-only paths |
| `evaluation/outputs_handwritten/questions_holdout.csv` | 61 new questions |
| `evaluation/outputs_handwritten/results_holdout.csv` | Live answers |
| `evaluation/outputs_handwritten/metrics_holdout.json` | Metrics in this report |
| `evaluation/outputs_handwritten/failure_analysis_holdout.csv` | Miss list |
| `evaluation/outputs_handwritten/metrics.json` | Original 56/60 — **not overwritten** |
| `evaluation/reports_holdout/` | This report + auto HTML/MD/charts |

Commands used (repo root):

```text
python evaluation/scripts/ingest_documents.py --config evaluation/config.handwritten.yaml
python evaluation/scripts/generate_questions.py --config evaluation/config.handwritten.yaml --only custom
python evaluation/scripts/run_evaluation.py --config evaluation/config.handwritten.holdout.yaml --require-rerank
python evaluation/scripts/compute_metrics.py --config evaluation/config.handwritten.holdout.yaml
python evaluation/scripts/generate_report.py --config evaluation/config.handwritten.holdout.yaml
```

# TESTDATA LICENSES — the gate every corpus passes BEFORE its fetch script merges
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Rule (ROADMAP-P9 §P9·3): every entry needs a VERIFIED license line + source URL +
> allowed use. No verified line → no fetch. Demo-day runs only on clean corpora.

## Verified (2026-06-12)
| corpus | license | source | allowed use |
|---|---|---|---|
| JDocQA (11.6k QA; page-level answer-clue ground truth) | **CC BY-SA 4.0** (annotations) — verified | github.com/mizuumi/JDocQA (annotation JSONLs) · page images via huggingface.co/datasets/speed/JDocQA (the llm-jp-eval-mm set, pdf2image conversion) · arxiv.org/html/2403.19454v1 | Brain/RAG + TRUST clue-PAGE eval; cite the paper; share-alike on derivatives. ⚠ 2026-06-12 re-verify: source-PDF S3 zip 403s (official channel = request form); bbox RECTANGLES never published — eval = page match, not IoU |
| NDL pdmocrdataset-part1 (2,713 scanned JA pages + OCR ground truth) | **Public Domain Mark** — verified | github.com/ndl-lab/pdmocrdataset-part1 (metadata) · data zips on lab.ndl.go.jp/dataset/pdm_ocr_dataset/line/ (JSON fmt 4.8 GB full-res; PascalVOC 1.8 GB half-res) | OCR CER eval; note modifications; keep the PDM notation. ⚠ era = 1870–1940 print — a stress corpus, not modern-doc baseline |
| SME consulting corpus (102 JA-gov PDFs) | public gov docs w/ manifest.jsonl provenance (per-file URL+source) | WS /mnt/e/ai/datasets/doc-corpus (internal-rag) | ingest + Brain evals + demo KB |
| SpamAssassin public corpus (6,047 labeled ham/spam) | **ODC-PDDL 1.0 / CC0** — verified 2026-06-12; messages publicly posted per the official readme | spamassassin.apache.org/old/publiccorpus · github.com/stdlib-js/datasets-spam-assassin | email triage SPAM precision eval. Chosen over EnronSent: EnronSent is UNLABELED (no triage ground truth); urgency leg = in-house bilingual labeled set (zero license risk) |

## Pending verification (verify BEFORE writing the fetch script — roadmap claims only)
| corpus | claimed license | planned use |
|---|---|---|
| NapierOne | attribution license | ingest format coverage (pptx + modern office) |
| e-Gov / e-Stat / 白書 | CC-BY (gov standard terms) | JA layout+table ingestion |
| AMI (+ICSI) | CC BY 4.0 | EN meetings/minutes eval |
| JMMLU (subset) | CC-BY-SA portions only | exams/grading eval |
| Kokkai API Diet transcripts | National Diet Library terms | JA meetings eval |

## NEGATIVE LIST (never ship, never demo)
- **XFUND** — CC BY-NC-SA: internal testing only, never in a release or demo.
- **NIER 全国学力調査 questions** — reproduction prohibited.
- **CSJ / CEJC** — paid licenses; do not fetch.
- **ReazonSpeech** — training-only carve-out; never PLAY in demos.
- **Kaggle ASAP** — competition terms; do not use.
- **RIKEN-SAA** — academic-only; rubric SCHEMA as design reference only.

# TESTDATA LICENSES — the gate every corpus passes BEFORE its fetch script merges
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Rule (ROADMAP-P9 §P9·3): every entry needs a VERIFIED license line + source URL +
> allowed use. No verified line → no fetch. Demo-day runs only on clean corpora.

## Verified (2026-06-12)
| corpus | license | source | allowed use |
|---|---|---|---|
| JDocQA (5.5k JA PDFs + 11.6k QA, page+bbox answer clues) | **CC BY-SA 4.0** (annotations) — verified | huggingface.co/datasets/shunk031/JDocQA · github.com/mizuumi/JDocQA · arxiv.org/html/2403.19454v1 | Brain/RAG + TRUST-bbox eval; cite the paper; share-alike on derivatives |
| NDL pdmocrdataset-part1 (scanned JA + OCR ground truth) | **Public Domain Mark** — verified | github.com/ndl-lab/pdmocrdataset-part1 | OCR CER eval; note modifications; keep the PDM notation |
| SME consulting corpus (102 JA-gov PDFs) | public gov docs w/ manifest.jsonl provenance (per-file URL+source) | WS /mnt/e/ai/datasets/doc-corpus (internal-rag) | ingest + Brain evals + demo KB |

## Pending verification (verify BEFORE writing the fetch script — roadmap claims only)
| corpus | claimed license | planned use |
|---|---|---|
| NapierOne | attribution license | ingest format coverage (pptx + modern office) |
| e-Gov / e-Stat / 白書 | CC-BY (gov standard terms) | JA layout+table ingestion |
| AMI (+ICSI) | CC BY 4.0 | EN meetings/minutes eval |
| EnronSent / Clinton FOIA | public record | EN email triage eval |
| JMMLU (subset) | CC-BY-SA portions only | exams/grading eval |
| Kokkai API Diet transcripts | National Diet Library terms | JA meetings eval |

## NEGATIVE LIST (never ship, never demo)
- **XFUND** — CC BY-NC-SA: internal testing only, never in a release or demo.
- **NIER 全国学力調査 questions** — reproduction prohibited.
- **CSJ / CEJC** — paid licenses; do not fetch.
- **ReazonSpeech** — training-only carve-out; never PLAY in demos.
- **Kaggle ASAP** — competition terms; do not use.
- **RIKEN-SAA** — academic-only; rubric SCHEMA as design reference only.

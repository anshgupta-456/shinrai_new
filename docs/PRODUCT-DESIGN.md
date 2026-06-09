# SHINRAI PRODUCT DESIGN — two products, one soul
> ⚡ **v2 (2026-06-10): `DESIGN-V2-SYNTHESIS.md` is the binding supplement** — produced by the
> 13-agent verified analysis fleet. It adds/overrides: §6 THE TRUST PILLAR (bbox-anchored citations
> end-to-end, canonical top-left PDF-points space, deterministic-extractors-own-bboxes law,
> citation verifier default-ON), the HYBRID parsing engine (LiteParse text+bbox+screenshots ·
> ODL tables · PaddleOCR-jpn OCR · internal-rag persistence/citation lift; NO PyMuPDF/Ghostscript —
> AGPL), the GBrain build (in-house on ns-gated stores: GBNF extraction on the 26B, bi-temporal
> edges, Sudachi FTS5 + RRF + Personalized-PageRank + rerank, LazyGraphRAG dirty-community
> summaries, go/no-go golden eval), the hermes module map (vendored fork @68a997f, mint-only write
> tools — hermes hooks are FAIL-OPEN so the moat is architectural, personas = AIAgent instances,
> one runtime per tenant×product), the odysseus lift-list (patterns only, zero code-lift),
> the P2 serving plan (ONE engine: llama.cpp server-cuda for genius/multimodal/embed/rerank +
> faster-whisper; 43.5/48GB ledger; --reasoning-budget retires the nothink-proxy), and the
> P4 build skeleton (repo layout + first 10 steps).
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10 (founder vision session)
> **Soul = hermes-agent (latest). Skin = Odysseus. Brain = SOTA graph-RAG. Models = 100% local
> (Gemma 4 26B-A4B QAT genius + 12B multimodal + bge-m3 + bge-reranker + local ASR).**
> Strip what's unnecessary from both references; keep what serves these two products.

## 1. The two products (one codebase now, separable at release — BY CONSTRUCTION)
**Shinrai Corporate** — the bilingual on-prem AI workspace:
| Surface | What it is |
|---|---|
| **Email** | IMAP + Google (Gmail) — read/triage/draft; sends ONLY through approve-then-send |
| **Calendar** | Google calendar — view/create-via-approval; holidays |
| **Meetings** | Google-Meet-like: record in-app AND upload audio (every common format) → on-prem ASR transcript → structured meeting minutes (template, JA/EN) → minutes land via approval |
| **Assistant** | the GOD-MODE multiagentic chat — can reach every feature's tools; the orchestrator persona |
| **Files** | uploads (all doc formats incl. scans → G3 OCR), preview, auto-ingest to Brain |
| **Settings** | UI language EN/JA (bilingual everywhere, zero leakage), dark/light/system theme |

**Shinrai Education** — AI grading + exam authoring:
| Surface | What it is |
|---|---|
| **Grading** | upload answer sheets (scans/PDF/images/other) → OCR (PaddleOCR-jpn path) → AI grades per-question vs rubric/source with rationale → teacher reviews/approves (HITL) |
| **Exams** | sources = books/files → ingest → exam-maker agent drafts question papers (difficulty/coverage controls) → teacher approves |
| **Files** | the same files+ingest spine, edu-scoped |
| **Assistant** | the same agent runtime with edu personas — chat does almost every task |

**Separation invariant**: Edu⟂Corp at EVERY layer (ns-gated stores, VDB indices, routes, personas) —
release-time split = flipping the SKU profile, not surgery. This was sacred before the wipe; it stays sacred.

## 2. The agent mesh (the "every page has its own agent" design)
**Decision: ONE agent runtime (the hermes-agent soul), MANY personas — not N siloed chatbots.**
A persona = system prompt + scoped toolset + scoped grounding + UI identity (e.g. 受信箱担当 / Inbox agent).

- **Page awareness**: the open page selects the ACTIVE persona (Email page → Inbox agent, with the
  open thread as page-context). The dock/float chat is the same runtime everywhere.
- **Handover**: the orchestrator (26B genius) classifies intent per turn. Off-domain ask → emit a visible
  `agent_handover {from, to, reason}` event → the target persona takes the turn (its tools + grounding).
  The UI animates the agent switch (auto screen-change on handover = the founder's ask; we navigate or
  surface the target page context). Multi-domain asks → a visible PLAN frame (gather → produce → act)
  with per-step persona attribution — the cross-domain promise made visible.
- **God mode**: the Assistant page persona = ALL toolsets, full Brain, cross-domain planning. God mode
  for READS + drafting; **every outward/mutating action still mints an HMAC approval — God proposes,
  the human disposes.** That HITL gate IS the product's trust moat (信頼).
- **Why this beats N independent agents**: one memory, one trace, one approval queue, no inter-bot
  protocol to debug; "handover" is a persona+scope swap inside one loop — reliable, auditable, and the
  hermes-agent architecture (one loop + skills/tools) maps onto it natively.

**From hermes-agent (keep)**: the agent loop, skill/tool registry + self-improving skills, cross-session
memory, context compression, scheduled/proactive automations, session search.
**From hermes-agent (drop)**: its auth, cloud model adapters, anything bypassing our moat.
**From Odysseus (keep)**: IA + look/feel patterns, list/detail rhythm, reading surfaces, agent-visibility UX.
**From Odysseus (drop)**: its backend, auth, data layer — skin only, on our editorial brand
(cream + terracotta, hanko seal, Fraunces/Inter + Zen Old Mincho/Zen Kaku Gothic).

## 3. The Brain (GBrain × hermes memory × SOTA graph-RAG, 100% on-prem)
Layered, ns-gated per product+tenant:
1. **Ingest spine**: every file/email/transcript → doc-ingest sidecar (parse, JA-aware chunk, tables,
   OCR fallback) → bge-m3 embeddings → chunk store + VDB (per-ns).
2. **Graph layer**: local entity/relation extraction on ingest (gemma, batched, no cloud) →
   `brain_nodes` + `brain_edges` (people, orgs, matters, dates, topics) — LightRAG-style topology
   at MiniRAG economics; community/topic summaries refreshed incrementally.
3. **Retrieval**: hybrid — vector + JA-tokenized keyword RRF (k=60, 0.7/0.3) → graph expansion
   (1-hop entity neighbors) → bge-reranker-v2-m3 → doc-scoped when page-context pins a document.
   Honest-skip on backend failure; citations always real ([n] → sources panel).
4. **Agent memory**: cross-session salience memory (hermes pattern) — explicit remember/forget,
   recency+salience recall injected as fenced UNTRUSTED reference.
5. **Trust fences**: retrieved text is DATA not instructions (delimiter fencing + neutralization);
   prompt-injection from documents cannot steer actions past the approval gate.

## 4. Runtime topology (all local)
- **Genius/orchestrator**: Gemma 4 26B-A4B QAT (llama.cpp :8003) — answers, plans, handover routing.
- **Multimodal**: Gemma 4 12B QAT + mmproj (:8092) — vision (images, figures), audio assist.
- **ASR**: local faster-whisper (kotoba-whisper JA + large-v3-turbo EN) — meetings transcripts.
- **Embed/Rerank**: bge-m3 (:8220) + bge-reranker-v2-m3 (:8221).
- **OCR**: PaddleOCR-jpn (doc-ingest sidecar, density-gated; recall 0.907 proven).
- **Model lineup is final: the two Gemmas only** (LFM2.5 dropped, founder 2026-06-10; decisions log: DECISIONS-2026-06-10.md).

## 5. What this changes in ROADMAP.md
- P4 builds the **persona mesh on the hermes soul** (not a genius-proxy port): agent runtime first,
  personas + handover events + PLAN frames as the core contract, HMAC approvals on every write tool.
- P4 FE = Odysseus-informed shell: one workspace shell, per-page list/detail + the ever-present agent.
- P5 Brain = the graph-RAG layer above (ingest spine already designed; G1–G5 slot in).
- P0 addition: re-clone hermes-agent (latest) + odysseus into `research/` as pattern references
  (OSS; the old clones died in the wipe).

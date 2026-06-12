# SHINRAI DESIGN LANGUAGE — the binding UX contract (P8·7)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Founder doctrine 2026-06-11: every page is designed for ITS tasks, actions and
> responsibilities — yet the whole product must feel like ONE maintained mind.
> Any new page or feature MUST pass this contract before it ships.

## 1. The one mental model
Every cockpit answers three questions the same way:
- **What is mine here?** (the page's data: threads, events, files, submissions…)
- **What needs me?** (pending approvals surface INLINE on the owning page — hanko stamp on approve)
- **What can the genius do for me here?** (the AssistantDock, page-scoped)

## 2. Page roles (tasks · actions · responsibilities)
| Page | Task surface | Write actions (always via moat) | Dock context |
|---|---|---|---|
| Assistant | open conversation, history rail, sources | any mint the persona offers | — (it IS the genius) |
| Email | thread list + reader | email_send_new/reply | selected thread |
| Calendar | week grid + event drawer | calendar_create/update | visible week/event |
| Meetings | today/upcoming/past + workspace | meeting_minutes_writeback | selected meeting |
| Files | upload→ingest→knowledge table | — (ingest is additive) | selected file |
| Brain | knowledge search console | — (read-only by design) | selected chunk |
| Grading (Edu) | submissions + review cockpit | grading_commit | selected submission |
| Exams (Edu) | sources + records cockpit | exam_publish | selected source |
| Approvals | the human's seal — ALL pending | approve/reject only | NO dock (human turf) |
| Settings | identity, locale, theme, integrations | — | NO dock |

## 3. The dock contract (Gemini pattern, SHINRAI-governed)
- One dock per page (`dock-<page>` persisted chat), launcher bottom-right with the 16px seal.
- Header: ↗ continue-in-assistant · side/wide · ⋮ (history ONLY — never duplicate sidebar nav).
- Context chips are VERBS for this page's responsibilities; 2 at rest, ≤3 after answers.
- Every answer is an object: copy, retry, citations w/ trust badges, mintable actions.
- Web/page context is UNTRUSTED data to the model; tenant data never leaves.

## 4. Visual constants (tokens in globals.css — never inline)
- Cream/ink/terracotta/gold; ink-tinted shadows (--shadow-1/2/3); washi grain on content areas only.
- Fraunces+Zen Old Mincho display / Inter+Zen Kaku body; JA gets :lang(ja) rules (1.9 leading, palt headings, kinsoku, no italics).
- Motion: entrance-only, --ease-out-soft, 120/200/320ms; the hanko stamp is THE celebratory animation — nothing else celebrates.
- Hanko seal placements are FIXED at four: login 96 · sidebar 24 · approval-stamp 40 · favicon. Adding a fifth requires founder sign-off.

## 5. Conversation surface rules
- Reasoning: shimmer "Thinking…" while streaming → "Thought for Ns" after. RAW CoT never renders (stored labelled in chat_turns.thinking).
- Answers render as real typography (md-answer); user messages stay literal pre-wrap.
- Citations are [n] chips everywhere they appear; verification badge + trust % on hover.
- **Composer (`ChatComposer`):** ONE glass pill on Assistant + every dock — textarea grows to 7 lines (hidden scrollbar), actions pinned bottom-right inside the pill: **+** attach (docs/images chip on upload), **mic** push-to-talk dictation (`POST /agent/transcribe` → on-prem ASR), **↑** terracotta send / ■ stop while streaming. Never separate floating attach/send rows.
- **Hanko (信):** ONE placement only — the header **DockLauncher** (opens the page dock). Wordmark is text “SHINRAI”; favicon is terracotta **S** monogram. Never on login, sidebar brand, briefing, approvals stamp, or floating buttons.

## 5b. Scroll doctrine (container-based, founder directive 2026-06-11)
- The BODY never scrolls: the shell is `h-screen overflow-hidden`; sidebar + topbar are part of the fixed frame.
- Every page is `flex h-full min-h-0 flex-col`: headers/composers are `shrink-0`; each content pane is `min-h-0 flex-1 overflow-y-auto`.
- Multi-pane pages (email, meetings, grading, exams): each pane scrolls INDEPENDENTLY on lg; below lg the page becomes one scrolling column.
- Never size with 100vh math (`calc(100vh-…)`) — heights flow from the flex frame.

## 6. The veto list (things we deliberately do NOT do)
- No dock on Approvals/Settings. No second settings entry anywhere.
- No raw markup, no raw CoT, no spinner-only loading (skeleton or shimmer with words).
- No new colors, fonts, shadows, or animations outside the tokens.
- No body scroll, no 100vh sizing hacks — the frame owns heights.
- No write action that bypasses an ApprovalCard.

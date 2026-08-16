---
title: Programme B — Meeting Intelligence
date: 2026-08-07
status: complete-programme-b
authority: OAD-SHINRAI-OS-001 · Meetings Runtime · Phase 6 platform (frozen)
---

# Programme B — Meeting Intelligence

First product programme on the completed Developer Platform.

## Posture

Meeting Intelligence owns **presentation · deterministic recipes · workspace integration · orchestration**.  
Meetings Runtime owns **ASR · transcript · audio · calendar · recording**.

```text
Desktop → Meeting Intelligence → (optional Dev Intelligence selection)
        → MI pipeline → Meetings Runtime → (minutes via existing Core genius path)
```

Never calls Spark/SIL directly. Never redesigns WR / Dev Runtime / Dev Intelligence / Desktop Experience.

## Flag

`SHINRAI_MEETING_INTELLIGENCE=1`

## Recipes (deterministic)

| Recipe | Role |
|---|---|
| `meeting.summary_v1` | Orchestrate Meetings Runtime minutes generate |
| `meeting.timeline_v1` | Speaker timeline from TranscriptIR |
| `meeting.actions_v1` | Action extract / complete / export |
| `meeting.search_v1` | Lexical meeting/transcript/action/speaker/date search |
| `meeting.followup_v1` | Calendar bind + follow-ups |

## Package

`projects/shinrai/BE/src/lib/meetingIntelligence/` · `routes/meetingIntelligence.ts`

## STOP

Brain Intelligence — **COMPLETE**. See [Programme D](programme-d-brain-intelligence.md). Await Founder approval before Plugin Runtime / Marketplace.

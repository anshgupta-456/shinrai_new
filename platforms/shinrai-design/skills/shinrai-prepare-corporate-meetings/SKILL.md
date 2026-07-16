---
name: shinrai-prepare-corporate-meetings
description: Prepare SHINRAI Corporate meeting briefs and evidence-linked minutes from authenticated calendar context, tenant knowledge, diarized transcripts, and recordings. Use for meeting preparation, agenda synthesis, decision and action-item extraction, transcript-grounded minutes, and approval-gated minutes writeback.
---

# Prepare Corporate Meetings

1. Confirm the meeting and every source belong to the authenticated Corporate tenant.
2. For preparation, combine the event title, time, attendees, description, relevant mail, and Corporate knowledge. Cite the evidence behind risks, decisions, and proposed agenda items.
3. For minutes, treat the diarized transcript as the verbatim backbone. Use audio-derived or model-polished information only to clarify it; never replace or contradict the transcript silently.
4. Produce concise sections for summary, decisions, action items with owner and due date, open questions, and notes. Use `[TBD]` for missing owners, dates, names, or decisions.
5. Preserve speaker and timestamp references when available. Mark uncertain attribution explicitly.
6. Minimize attendee and confidential information and never cross tenant or product boundaries.
7. If persistence is requested, prepare only a `meeting_minutes_writeback` approval draft for the Core moat.
8. Never approve, persist, publish, email, or otherwise execute the minutes. State that the result remains pending human approval.

# EMAIL + CALENDAR PLAN (Odysseus lift → Shristyverse property)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10 (verified vs research/odysseus)

**Finding:** Odysseus has REAL, mature **IMAP/SMTP email** + **CalDAV calendar** logic — but NO native
Gmail/Google-Calendar API, NO Microsoft, and NO approval gate (every send/write is direct). So we LIFT the
read/sync/draft/threading/recurrence/SSRF logic, BUILD native Google + Microsoft OAuth ourselves (founder's
no-relay rule rules out Odysseus's external-Gmail-MCP shortcut), and INTERCEPT 100% of writes through the moat.

## LIFT (rebuild as our property, on Node/TS + ns-gated stores + brand)
- IMAP discipline: SSL/STARTTLS branch, socket timeout, orphan-socket cleanup on failed login.
- Provider-aware folder resolution (IMAP \Trash/\Archive/\Junk flags + Gmail `[Gmail]/…` names) + mailbox quoting.
- IMAP search semantics (UNSEEN/UNANSWERED/ALL; OR FROM/SUBJECT/TEXT across INBOX+Sent+Archive); MIME decode.
- Threading on reply (In-Reply-To/References, Re: prefix, reply-all CC = To+Cc minus self).
- Draft-as-document pattern (source-UID/folder/message-id metadata + quote-merge) — reviewable, never sent.
- AI-reply writing-style injection; owner→TENANT-scoped triage cache (summary/suggested-reply/spam, "Needs you").
- CalDAV one-way pull (URL-hash cal id, upsert-by-VEVENT-UID, windowed prune); Google CalDAV principal→events fix.
- **CalDAV/IMAP SSRF hardening** (validate host, block loopback/link-local/private IPs w/ DNS, max_redirects=0)
  — default ODYSSEUS_ALLOW_PRIVATE off in shipped SKUs. Critical for tenant-supplied URLs.
- RRULE storage + expansion (dateutil, UNTIL/DTSTART tz reconciliation, cap); user-tz NL datetime parsing.
- enc:-prefix idempotent secret-at-rest PATTERN (but AES-256-GCM, not Fernet; no bare key-on-disk).

## REFUSE
- ALL direct-send/direct-write paths (SMTP send, calendar create/update→immediate CalDAV push).
- The auto-apply email→calendar extraction (LLM silently creating events) → keep extraction as a SUGGESTION → approval.
- The external Gmail MCP relay (@gongrzhe/server-gmail-autoauth-mcp) — third-party, outside trust boundary.
- Odysseus's auth/owner/document data layer (single-machine) — replaced by ns-gated tenant_id+product + Supabase.
- The generic app_api loopback write escape-hatch. Fernet single-machine crypto. Global-Message-ID cache scoping.

## BUILD (SHINRAI)
- **OAuth (native, ours):** Google web-server flow — Gmail `gmail.modify` (read/label/DRAFT — NOT gmail.send
  for the agent; sending is server-side post-approval), Calendar `calendar.events`; offline refresh; AES-256-GCM
  token-at-rest; per-tenant BYO OAuth client to sidestep central verification. Microsoft Graph
  (Mail.ReadWrite + Calendars.ReadWrite; Mail.Send held server-side) — NET-NEW (Odysseus has nothing). IMAP/SMTP
  XOAUTH2 for Gmail/M365; app-password+STARTTLS for Yahoo!JP/hosted. CalDAV fallback for iCloud/Nextcloud.
- **Sync:** Gmail users.watch→Pub/Sub + history delta (poll fallback); Calendar events.watch + syncToken; IMAP IDLE
  else poll; CalDAV windowed pull. Tenant-scoped, jittered.
- **Data model (6-pt ns-gated, tenant_id+product):** email_accounts · inbox_threads/messages(+account_id,source) ·
  calendar_cals(source local|google|caldav)/calendar_events(uid,rrule,origin) · email_ai_cache (tenant-scoped).
- **Agent tools:** READ/TRIAGE/DRAFT only (email_list/search/read/draft/draft_reply; calendar_list/propose). NO
  send/create tool exists. WRITES mint an approval_draft:
    send reply → `email_send_reply_draft` · send new → `email_send_new_draft`
    create event → `calendar_create_event` · update/delete event → `calendar_update_event`
  (all 4 already in the frozen 10-member union — NO widening). landApproval runs the real Gmail/SMTP/CalDAV
  executor post-verify; SHINRAI_OUTBOUND_SEND default OFF.
- **Bilingual:** reply/event artifacts follow recipient/source-thread language; UI chrome follows UI locale.

/**
 * Meeting Search — lexical search across meetings, transcripts, actions, speakers, dates.
 * Deterministic (no Spark embeddings).
 */

import type { Product } from "../product.ts";
import { catalogSearch, findTranscriptForMeeting, listCatalogMeetings } from "./meetingsRuntime.ts";
import { listActions, extractActions } from "./actions.ts";
import { searchTranscript } from "./transcript.ts";
import type { MeetingSearchHit } from "./types.ts";

export function searchMeetingsIntelligence(
    tenant: string,
    product: Product,
    query: string,
    opts: { meeting_id?: string | null; limit?: number } = {},
): MeetingSearchHit[] {
    const q = String(query || "").trim();
    const limit = opts.limit ?? 30;
    if (!q) return [];
    const hits: MeetingSearchHit[] = [];
    const lower = q.toLowerCase();

    // Catalog / title
    for (const h of catalogSearch(tenant, product, q, Math.min(limit, 10))) {
        hits.push({
            kind: "meeting",
            meeting_id: h.meeting_id,
            score: 4,
            snippet: h.title,
            meta: { status: h.status },
        });
    }

    // Date search
    if (/\d{4}-\d{2}-\d{2}/.test(q) || /\d{1,2}\/\d{1,2}/.test(q)) {
        for (const m of listCatalogMeetings(tenant, product, 100)) {
            const hay = `${m.starts_at} ${m.updated_at}`;
            if (hay.includes(q) || hay.includes(lower)) {
                hits.push({
                    kind: "date",
                    meeting_id: m.meeting_id,
                    score: 3,
                    snippet: hay,
                });
            }
        }
    }

    const meetingIds = opts.meeting_id
        ? [opts.meeting_id]
        : [...new Set(hits.map((h) => h.meeting_id))].slice(0, 10);

    // If no catalog hits, scan all meetings lightly
    if (!meetingIds.length) {
        for (const m of listCatalogMeetings(tenant, product, 30)) {
            meetingIds.push(m.meeting_id);
        }
    }

    for (const meetingId of meetingIds) {
        for (const t of searchTranscript(tenant, product, meetingId, q).slice(0, 8)) {
            hits.push({
                kind: "transcript",
                meeting_id: meetingId,
                score: t.score,
                snippet: `[${t.speaker}] ${t.text}`.slice(0, 240),
                meta: { start_s: t.start_s, speaker: t.speaker },
            });
            hits.push({
                kind: "speaker",
                meeting_id: meetingId,
                score: t.speaker.toLowerCase().includes(lower) ? t.score + 2 : t.score,
                snippet: t.speaker,
                meta: { start_s: t.start_s },
            });
        }

        let actions = listActions(tenant, meetingId);
        if (!actions.length) {
            const tr = findTranscriptForMeeting(tenant, product, meetingId);
            if (tr) actions = extractActions(tenant, product, meetingId);
        }
        for (const a of actions) {
            const hay = `${a.owner} ${a.action} ${a.due || ""}`.toLowerCase();
            if (hay.includes(lower)) {
                hits.push({
                    kind: "action",
                    meeting_id: meetingId,
                    score: 3,
                    snippet: `${a.owner}: ${a.action}`,
                    meta: { action_id: a.action_id },
                });
            }
        }
    }

    // Dedup by kind+meeting+snippet prefix
    const seen = new Set<string>();
    const uniq: MeetingSearchHit[] = [];
    for (const h of hits.sort((a, b) => b.score - a.score)) {
        const k = `${h.kind}:${h.meeting_id}:${h.snippet.slice(0, 40)}`;
        if (seen.has(k)) continue;
        seen.add(k);
        uniq.push(h);
        if (uniq.length >= limit) break;
    }
    return uniq;
}

/**
 * Transcript Intelligence — viewer model, speakers, timeline, search, bookmarks, highlights.
 * Deterministic over Meetings Runtime TranscriptIR.
 */

import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { findTranscriptForMeeting } from "./meetingsRuntime.ts";
import type { MeetingBookmark, MeetingHighlight, TimelineEntry } from "./types.ts";

const bookmarks = new Map<string, MeetingBookmark[]>();
const highlights = new Map<string, MeetingHighlight[]>();

function key(tenant: string, meetingId: string): string {
    return `${tenant}\0${meetingId}`;
}

export function buildTranscriptView(
    tenant: string,
    product: Product,
    meetingId: string,
): {
    ok: boolean;
    transcript: Record<string, unknown> | null;
    speakers: Array<{ id: string; display_name: string; segment_count: number }>;
    error?: string;
} {
    const found = findTranscriptForMeeting(tenant, product, meetingId);
    if (!found) {
        return { ok: false, transcript: null, speakers: [], error: "transcript_not_ready" };
    }
    const ir = found.ir;
    const segments = found.segments;
    const speakerCounts = new Map<string, number>();
    for (const s of segments) {
        speakerCounts.set(s.speaker, (speakerCounts.get(s.speaker) || 0) + 1);
    }
    const speakers = [...speakerCounts.entries()].map(([id, segment_count]) => ({
        id,
        display_name: ir?.speaker_overrides?.[id]?.display_name || id,
        segment_count,
    }));
    return {
        ok: true,
        transcript: ir
            ? (ir as unknown as Record<string, unknown>)
            : {
                  schema_version: "shinrai.transcript_ir/v1",
                  meeting_id: meetingId,
                  segments,
                  speakers: [...speakerCounts.keys()],
                  full_text: segments.map((s) => s.text).join("\n"),
                  legacy_inline: true,
              },
        speakers,
    };
}

export function buildTimeline(
    tenant: string,
    product: Product,
    meetingId: string,
): { ok: boolean; timeline: TimelineEntry[]; error?: string } {
    const found = findTranscriptForMeeting(tenant, product, meetingId);
    if (!found) return { ok: false, timeline: [], error: "transcript_not_ready" };
    const timeline: TimelineEntry[] = [];
    let prevEnd = 0;
    found.segments.forEach((s, i) => {
        if (s.start - prevEnd > 0.4) {
            timeline.push({
                entry_id: `gap_${i}`,
                start_s: prevEnd,
                end_s: s.start,
                speaker: "",
                text: "",
                kind: "gap",
            });
        }
        timeline.push({
            entry_id: found.ir?.segments?.[i]?.segment_id || `seg_${i + 1}`,
            start_s: s.start,
            end_s: s.end,
            speaker: s.speaker,
            text: s.text,
            kind: "speech",
        });
        prevEnd = Math.max(prevEnd, s.end);
    });
    return { ok: true, timeline };
}

export function searchTranscript(
    tenant: string,
    product: Product,
    meetingId: string,
    query: string,
): Array<{ start_s: number; end_s: number; speaker: string; text: string; score: number }> {
    const q = String(query || "").trim().toLowerCase();
    if (!q) return [];
    const found = findTranscriptForMeeting(tenant, product, meetingId);
    if (!found) return [];
    const tokens = q.split(/\s+/).filter(Boolean);
    return found.segments
        .map((s) => {
            const named = found.ir?.speaker_overrides?.[s.speaker]?.display_name?.trim() || "";
            const hay = `${s.speaker} ${named} ${s.text}`.toLowerCase();
            let score = 0;
            if (hay.includes(q)) score += 5;
            for (const t of tokens) if (hay.includes(t)) score += 1;
            return { start_s: s.start, end_s: s.end, speaker: s.speaker, text: s.text, score };
        })
        .filter((h) => h.score > 0)
        .sort((a, b) => b.score - a.score)
        .slice(0, 50);
}

export function addBookmark(
    tenant: string,
    meetingId: string,
    input: { start_s: number; label: string; segment_id?: string },
): MeetingBookmark {
    const b: MeetingBookmark = {
        bookmark_id: `bm_${randomUUID().slice(0, 8)}`,
        meeting_id: meetingId,
        segment_id: input.segment_id || null,
        start_s: Number(input.start_s) || 0,
        label: String(input.label || "bookmark").slice(0, 200),
        created_at: new Date().toISOString(),
    };
    const k = key(tenant, meetingId);
    const list = bookmarks.get(k) || [];
    list.unshift(b);
    bookmarks.set(k, list.slice(0, 200));
    return b;
}

export function listBookmarks(tenant: string, meetingId: string): MeetingBookmark[] {
    return [...(bookmarks.get(key(tenant, meetingId)) || [])];
}

export function addHighlight(
    tenant: string,
    meetingId: string,
    input: { start_s: number; end_s: number; text: string; color?: string },
): MeetingHighlight {
    const h: MeetingHighlight = {
        highlight_id: `hl_${randomUUID().slice(0, 8)}`,
        meeting_id: meetingId,
        start_s: Number(input.start_s) || 0,
        end_s: Number(input.end_s) || 0,
        text: String(input.text || "").slice(0, 2000),
        color: input.color,
        created_at: new Date().toISOString(),
    };
    const k = key(tenant, meetingId);
    const list = highlights.get(k) || [];
    list.unshift(h);
    highlights.set(k, list.slice(0, 200));
    return h;
}

export function listHighlights(tenant: string, meetingId: string): MeetingHighlight[] {
    return [...(highlights.get(key(tenant, meetingId)) || [])];
}

export function _resetTranscriptChromeForTests(): void {
    bookmarks.clear();
    highlights.clear();
}

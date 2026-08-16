/**
 * meetingCatalog.ts — local-first meetings SoR touch points (ASR / minutes).
 * Fail-soft: no-op when LOCAL_FIRST is off or catalog is unavailable.
 */
import type { Product } from "./product.ts";
import {
    isLocalFirst,
    openLocalChatStore,
    type MeetingRow,
} from "./localFirst/index.ts";

export type MeetingCatalogTouch = {
    tenant: string;
    product: Product;
    meetingId: string;
    title?: string;
    status?: string;
    has_transcript?: boolean;
    has_minutes?: boolean;
    starts_at?: string;
    env?: NodeJS.ProcessEnv;
};

/**
 * Upsert a meetings catalog row. Preserves prior flags/title when omitted.
 * Returns null when local-first is off or the write fails (never throws).
 */
export function touchMeetingCatalog(opts: MeetingCatalogTouch): MeetingRow | null {
    const env = opts.env || process.env;
    const product = opts.product;
    if (!isLocalFirst(env) || product === "factory") return null;
    const meetingId = String(opts.meetingId || "").trim().slice(0, 120);
    if (!meetingId) return null;
    try {
        const store = openLocalChatStore(opts.tenant, product, env);
        const prior = store.getMeeting(meetingId);
        const hasTranscript =
            opts.has_transcript === undefined
                ? (prior?.has_transcript ?? 0)
                : opts.has_transcript
                  ? 1
                  : 0;
        const hasMinutes =
            opts.has_minutes === undefined
                ? (prior?.has_minutes ?? 0)
                : opts.has_minutes
                  ? 1
                  : 0;
        return store.upsertMeeting({
            meeting_id: meetingId,
            title: (opts.title || prior?.title || meetingId).slice(0, 240),
            starts_at: opts.starts_at ?? prior?.starts_at ?? "",
            status: opts.status || prior?.status || "draft",
            has_transcript: hasTranscript,
            has_minutes: hasMinutes,
            updated_at: new Date().toISOString(),
            meta: prior?.meta ?? "",
        });
    } catch {
        return null;
    }
}

export type MeetingSearchHit = {
    meeting_id: string;
    title: string;
    status: string;
    has_transcript: boolean;
    has_minutes: boolean;
    updated_at: string;
    starts_at: string;
};

/**
 * Omnisearch meetings facet — local-first catalog by title/id;
 * non-local-first falls back to transcript/minutes file names.
 */
export function searchMeetingsFacet(opts: {
    tenant: string;
    product: Product;
    query: string;
    limit?: number;
    listFiles?: () => Array<{ kind: string; name: string; meta: string; created_at?: string }>;
    env?: NodeJS.ProcessEnv;
}): MeetingSearchHit[] {
    const q = String(opts.query || "").trim().toLowerCase();
    const limit = Math.min(8, Math.max(1, opts.limit ?? 5));
    if (!q) return [];
    const env = opts.env || process.env;
    if (isLocalFirst(env) && opts.product !== "factory") {
        try {
            const store = openLocalChatStore(opts.tenant, opts.product, env);
            return store
                .listMeetings(200)
                .filter(
                    (m) =>
                        m.title.toLowerCase().includes(q) ||
                        m.meeting_id.toLowerCase().includes(q),
                )
                .slice(0, limit)
                .map((m) => ({
                    meeting_id: m.meeting_id,
                    title: m.title,
                    status: m.status,
                    has_transcript: Boolean(m.has_transcript),
                    has_minutes: Boolean(m.has_minutes),
                    updated_at: m.updated_at,
                    starts_at: m.starts_at || "",
                }));
        } catch {
            /* fall through to files */
        }
    }
    if (!opts.listFiles) return [];
    const hits: MeetingSearchHit[] = [];
    const seen = new Set<string>();
    for (const f of opts.listFiles()) {
        if (f.kind !== "transcript" && f.kind !== "minutes") continue;
        let meetingId = "";
        let title = f.name;
        try {
            const meta = JSON.parse(f.meta || "{}") as Record<string, unknown>;
            if (typeof meta.meeting_id === "string") meetingId = meta.meeting_id;
            if (typeof meta.title === "string" && meta.title.trim()) title = meta.title;
        } catch {
            /* ignore */
        }
        if (!meetingId) {
            const m = /^(?:transcript|minutes):(.+)$/.exec(f.name);
            if (m) meetingId = m[1];
        }
        if (!meetingId || seen.has(meetingId)) continue;
        const hay = `${title} ${meetingId} ${f.name}`.toLowerCase();
        if (!hay.includes(q)) continue;
        seen.add(meetingId);
        hits.push({
            meeting_id: meetingId,
            title: title.slice(0, 240),
            status: f.kind === "minutes" ? "minutes_ready" : "transcribed",
            has_transcript: f.kind === "transcript" || f.kind === "minutes",
            has_minutes: f.kind === "minutes",
            updated_at: f.created_at || "",
            starts_at: "",
        });
        if (hits.length >= limit) break;
    }
    return hits;
}

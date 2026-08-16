/**
 * Meetings Runtime bridge — consume ASR/transcript/catalog/files only.
 * Never calls Spark or SIL. Never reimplements ASR.
 */

import type { Product } from "../product.ts";
import { openNs } from "../nsDb.ts";
import {
    isLocalFirst,
    openLocalChatStore,
    type LocalChatStore,
} from "../localFirst/index.ts";
import {
    loadTranscriptIR,
    segmentsFromTranscriptMeta,
    type TranscriptIR,
} from "../meetingTranscript.ts";
import type { TranscriptSegment } from "../meetingMinutes.ts";
import { generateMeetingMinutes } from "../meetingMinutes.ts";
import type { Locale } from "../prompts.ts";
import { searchMeetingsFacet } from "../meetingCatalog.ts";

type FilesHandle = LocalChatStore | ReturnType<typeof openNs>;

export function meetingsFilesHandle(tenant: string, product: Product): FilesHandle {
    if (isLocalFirst() && product !== "factory") {
        return openLocalChatStore(tenant, product);
    }
    return openNs(tenant, product);
}

export function findTranscriptForMeeting(
    tenant: string,
    product: Product,
    meetingId: string,
): {
    file_id: string;
    segments: TranscriptSegment[];
    meta: Record<string, unknown>;
    ir: TranscriptIR | null;
} | null {
    const h = meetingsFilesHandle(tenant, product);
    const rows = h.listFiles().filter((f) => f.kind === "transcript");
    for (const row of rows) {
        try {
            const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
            if (meta.meeting_id !== meetingId) continue;
            const segments = segmentsFromTranscriptMeta(tenant, product, meta);
            if (segments && segments.length > 0) {
                return {
                    file_id: row.file_id,
                    segments,
                    meta,
                    ir: loadTranscriptIR(tenant, product, meta),
                };
            }
        } catch {
            /* skip */
        }
    }
    return null;
}

export function listMeetingFiles(tenant: string, product: Product, meetingId: string) {
    const h = meetingsFilesHandle(tenant, product);
    const out: Array<{ file_id: string; kind: string; name: string; meta: Record<string, unknown>; created_at: string }> =
        [];
    for (const row of h.listFiles()) {
        if (!["recording", "transcript", "minutes"].includes(row.kind)) continue;
        try {
            const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
            if (meta.meeting_id !== meetingId) continue;
            out.push({
                file_id: row.file_id,
                kind: row.kind,
                name: row.name,
                meta,
                created_at: row.created_at || "",
            });
        } catch {
            /* skip */
        }
    }
    return out;
}

export function listCatalogMeetings(tenant: string, product: Product, limit = 100) {
    if (isLocalFirst() && product !== "factory") {
        try {
            return openLocalChatStore(tenant, product).listMeetings(limit);
        } catch {
            return [];
        }
    }
    // Derive from files when catalog unavailable.
    const h = meetingsFilesHandle(tenant, product);
    const byId = new Map<
        string,
        {
            meeting_id: string;
            title: string;
            status: string;
            has_transcript: number;
            has_minutes: number;
            starts_at: string;
            updated_at: string;
        }
    >();
    for (const f of h.listFiles()) {
        if (!["recording", "transcript", "minutes"].includes(f.kind)) continue;
        let meetingId = "";
        let title = f.name;
        let status = "unknown";
        try {
            const meta = JSON.parse(f.meta || "{}") as Record<string, unknown>;
            if (typeof meta.meeting_id === "string") meetingId = meta.meeting_id;
            if (typeof meta.title === "string" && meta.title) title = meta.title;
            if (typeof meta.status === "string") status = meta.status;
        } catch {
            /* */
        }
        if (!meetingId) continue;
        const cur = byId.get(meetingId) || {
            meeting_id: meetingId,
            title,
            status,
            has_transcript: 0,
            has_minutes: 0,
            starts_at: "",
            updated_at: f.created_at || "",
        };
        if (f.kind === "transcript") cur.has_transcript = 1;
        if (f.kind === "minutes") {
            cur.has_minutes = 1;
            cur.status = "minutes_ready";
        }
        if (f.kind === "recording" && status === "transcribing") cur.status = "transcribing";
        if (f.kind === "recording" && status === "failed") cur.status = "failed";
        if (f.kind === "transcript" && cur.status === "unknown") cur.status = "transcribed";
        cur.updated_at = f.created_at || cur.updated_at;
        byId.set(meetingId, cur);
    }
    return [...byId.values()].slice(0, limit);
}

export function catalogSearch(
    tenant: string,
    product: Product,
    query: string,
    limit = 8,
) {
    return searchMeetingsFacet({
        tenant,
        product,
        query,
        limit,
        listFiles: () =>
            meetingsFilesHandle(tenant, product)
                .listFiles()
                .map((f) => ({
                    kind: f.kind,
                    name: f.name,
                    meta: f.meta,
                    created_at: f.created_at,
                })),
    });
}

/** Delegate summary to Meetings Runtime genius path (not Spark direct). */
export async function runtimeGenerateMinutes(opts: {
    meetingTitle: string;
    segments: TranscriptSegment[];
    locale: Locale;
    template?: string;
    notes?: string;
    /**
     * Namespace forwarded to the minutes generator, which is the module that owns
     * the seam decision. Passing it here — rather than reaching for the seam from
     * inside `meetingIntelligence/` — is what keeps the executor's "NEVER calls
     * Spark/SIL directly" fence true.
     */
    ns?: { tenantId: string; product?: Product; userId?: string };
}): Promise<string> {
    return generateMeetingMinutes(opts);
}

export function findMinutesMarkdown(
    tenant: string,
    product: Product,
    meetingId: string,
): string | null {
    const h = meetingsFilesHandle(tenant, product);
    for (const row of h.listFiles().filter((f) => f.kind === "minutes")) {
        try {
            const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
            if (meta.meeting_id !== meetingId) continue;
            if (typeof meta.minutes_md === "string") return meta.minutes_md;
            if (typeof meta.body === "string") return meta.body;
            // Some rows store body in file content fields — try name/meta only.
            if (typeof meta.content === "string") return meta.content;
        } catch {
            /* */
        }
    }
    return null;
}

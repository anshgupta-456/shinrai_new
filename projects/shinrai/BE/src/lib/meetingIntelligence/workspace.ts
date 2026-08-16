/**
 * Meeting Workspace — list / browser / metadata / status / folders.
 */

import type { Product } from "../product.ts";
import { listCatalogMeetings, listMeetingFiles } from "./meetingsRuntime.ts";
import type { MeetingFolder, MeetingStatus, MeetingWorkspaceItem } from "./types.ts";

function asStatus(raw: string, hasTranscript: boolean, hasMinutes: boolean): MeetingStatus {
    const s = String(raw || "").toLowerCase();
    if (hasMinutes) return "minutes_ready";
    if (s === "transcribing" || s === "recording" || s === "failed" || s === "draft" || s === "scheduled") {
        return s as MeetingStatus;
    }
    if (hasTranscript) return "transcribed";
    if (s === "minutes_ready") return "minutes_ready";
    return s ? ("unknown" as MeetingStatus) : "draft";
}

function folderOf(item: {
    meeting_id: string;
    status: MeetingStatus;
    starts_at: string;
}): MeetingFolder {
    if (item.meeting_id.startsWith("adhoc")) return "adhoc";
    if (item.status === "scheduled") return "scheduled";
    if (item.status === "failed") return "inbox";
    if (item.starts_at) {
        const t = Date.parse(item.starts_at);
        if (Number.isFinite(t) && t > Date.now() + 60_000) return "scheduled";
    }
    return "recent";
}

export function listMeetingWorkspace(
    tenant: string,
    product: Product,
    opts: { folder?: MeetingFolder | "all"; limit?: number } = {},
): MeetingWorkspaceItem[] {
    const limit = opts.limit ?? 100;
    const rows = listCatalogMeetings(tenant, product, limit * 2);
    const items = rows.map((r) => {
        const has_transcript = Boolean(r.has_transcript);
        const has_minutes = Boolean(r.has_minutes);
        const status = asStatus(r.status, has_transcript, has_minutes);
        const item: MeetingWorkspaceItem = {
            meeting_id: r.meeting_id,
            title: r.title || r.meeting_id,
            status,
            folder: folderOf({
                meeting_id: r.meeting_id,
                status,
                starts_at: r.starts_at || "",
            }),
            has_transcript,
            has_minutes,
            starts_at: r.starts_at || "",
            updated_at: r.updated_at || "",
            calendar_event_id: r.meeting_id.startsWith("adhoc") ? null : r.meeting_id,
        };
        return item;
    });
    const filtered =
        !opts.folder || opts.folder === "all"
            ? items
            : items.filter((i) => i.folder === opts.folder);
    return filtered
        .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))
        .slice(0, limit);
}

export function getMeetingMetadata(
    tenant: string,
    product: Product,
    meetingId: string,
): {
    meeting: MeetingWorkspaceItem | null;
    files: ReturnType<typeof listMeetingFiles>;
} {
    const all = listMeetingWorkspace(tenant, product, { limit: 500 });
    const meeting = all.find((m) => m.meeting_id === meetingId) || null;
    const files = listMeetingFiles(tenant, product, meetingId);
    if (!meeting && files.length) {
        const has_transcript = files.some((f) => f.kind === "transcript");
        const has_minutes = files.some((f) => f.kind === "minutes");
        const rec = files.find((f) => f.kind === "recording");
        const status = asStatus(
            String(rec?.meta?.status || ""),
            has_transcript,
            has_minutes,
        );
        return {
            meeting: {
                meeting_id: meetingId,
                title: meetingId,
                status,
                folder: folderOf({ meeting_id: meetingId, status, starts_at: "" }),
                has_transcript,
                has_minutes,
                starts_at: "",
                updated_at: files[0]?.created_at || "",
                calendar_event_id: meetingId.startsWith("adhoc") ? null : meetingId,
            },
            files,
        };
    }
    return { meeting, files };
}

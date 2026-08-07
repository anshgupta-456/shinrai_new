/**
 * Meeting Memory — past / related / documents / actions / workspace context.
 */

import type { Product } from "../product.ts";
import { listMeetingWorkspace, getMeetingMetadata } from "./workspace.ts";
import { listActions, extractActions } from "./actions.ts";
import { findTranscriptForMeeting } from "./meetingsRuntime.ts";
import type { MeetingMemory, MeetingWorkspaceItem } from "./types.ts";

const DOC_RE =
    /\b([\w./-]+\.(?:pdf|docx?|xlsx?|pptx?|md|txt|png|jpe?g))\b/gi;

export function buildMeetingMemory(
    tenant: string,
    product: Product,
    meetingId: string,
): MeetingMemory {
    const all = listMeetingWorkspace(tenant, product, { limit: 200 });
    const current = all.find((m) => m.meeting_id === meetingId) || null;
    const past = all
        .filter((m) => m.meeting_id !== meetingId)
        .filter((m) => m.has_transcript || m.has_minutes)
        .slice(0, 20);

    const related = findRelated(current, all).slice(0, 10);

    let actions = listActions(tenant, meetingId);
    if (!actions.length) actions = extractActions(tenant, product, meetingId);

    const referenced_documents = extractDocuments(tenant, product, meetingId);
    const { files } = getMeetingMetadata(tenant, product, meetingId);

    return {
        meeting_id: meetingId,
        past_meetings: past,
        related_meetings: related,
        referenced_documents,
        referenced_actions: actions,
        workspace_context: {
            product,
            file_count: files.length,
            has_transcript: current?.has_transcript ?? files.some((f) => f.kind === "transcript"),
            has_minutes: current?.has_minutes ?? files.some((f) => f.kind === "minutes"),
            status: current?.status || "unknown",
            folder: current?.folder || "recent",
            calendar_event_id: current?.calendar_event_id || null,
        },
    };
}

function findRelated(
    current: MeetingWorkspaceItem | null,
    all: MeetingWorkspaceItem[],
): MeetingWorkspaceItem[] {
    if (!current) return all.slice(0, 5);
    const tokens = tokenize(current.title);
    return all
        .filter((m) => m.meeting_id !== current.meeting_id)
        .map((m) => ({
            m,
            score: tokenize(m.title).filter((t) => tokens.includes(t)).length,
        }))
        .filter((x) => x.score > 0)
        .sort((a, b) => b.score - a.score)
        .map((x) => x.m);
}

function tokenize(s: string): string[] {
    return String(s || "")
        .toLowerCase()
        .split(/[^a-z0-9\u3040-\u30ff\u4e00-\u9faf]+/i)
        .filter((t) => t.length >= 2);
}

function extractDocuments(
    tenant: string,
    product: Product,
    meetingId: string,
): Array<{ name: string; path_or_id: string }> {
    const found = findTranscriptForMeeting(tenant, product, meetingId);
    const text = found
        ? found.ir?.full_text || found.segments.map((s) => s.text).join("\n")
        : "";
    const docs: Array<{ name: string; path_or_id: string }> = [];
    const seen = new Set<string>();
    let m: RegExpExecArray | null;
    const re = new RegExp(DOC_RE.source, "gi");
    while ((m = re.exec(text))) {
        const name = m[1];
        if (seen.has(name)) continue;
        seen.add(name);
        docs.push({ name, path_or_id: name });
        if (docs.length >= 20) break;
    }
    return docs;
}

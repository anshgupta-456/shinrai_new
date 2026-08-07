/**
 * Action Intelligence — extract / own / due / priority / complete / export.
 * Deterministic parsers over minutes markdown + transcript heuristics.
 */

import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { findMinutesMarkdown, findTranscriptForMeeting } from "./meetingsRuntime.ts";
import type { ActionItem } from "./types.ts";

const store = new Map<string, ActionItem[]>();

function key(tenant: string, meetingId: string): string {
    return `${tenant}\0${meetingId}`;
}

/** Parse markdown action tables: | Owner | Action | Due | */
export function parseActionsFromMinutes(meetingId: string, markdown: string): ActionItem[] {
    const lines = String(markdown || "").split(/\r?\n/);
    const out: ActionItem[] = [];
    let inTable = false;
    for (const line of lines) {
        if (/action\s*items/i.test(line) || /アクション/.test(line)) {
            inTable = true;
            continue;
        }
        if (inTable && line.startsWith("##")) break;
        if (!inTable) continue;
        if (!/\|/.test(line)) continue;
        if (/^\|\s*-+/.test(line) || /owner\s*\|\s*action/i.test(line)) continue;
        const parts = line
            .split("|")
            .map((c) => c.trim())
            .filter((_, i, a) => i > 0 && i < a.length - 1);
        if (parts.length < 2) continue;
        const owner = parts[0] || "[TBD]";
        const action = parts[1] || "";
        const due = parts[2] && parts[2] !== "[TBD]" ? parts[2] : null;
        if (!action || /^-+$/.test(action)) continue;
        out.push({
            action_id: `act_${randomUUID().slice(0, 10)}`,
            owner,
            action,
            due,
            priority: /urgent|asap|高|至急/i.test(action) ? "high" : "normal",
            completed: false,
            source: "minutes_table",
            meeting_id: meetingId,
        });
    }
    return out;
}

/** Heuristic: lines like "Alice will … by Friday" / 「〜が〜する」 */
export function parseActionsFromTranscript(
    meetingId: string,
    segments: Array<{ speaker: string; text: string }>,
): ActionItem[] {
    const out: ActionItem[] = [];
    for (const s of segments) {
        const t = s.text || "";
        if (
            /\b(will|shall|action item|please|todo|due)\b/i.test(t) ||
            /してください|お願いします|担当|期限/.test(t)
        ) {
            out.push({
                action_id: `act_${randomUUID().slice(0, 10)}`,
                owner: s.speaker || "[TBD]",
                action: t.slice(0, 400),
                due: null,
                priority: /urgent|asap|至急/i.test(t) ? "high" : "normal",
                completed: false,
                source: "transcript_heuristic",
                meeting_id: meetingId,
            });
        }
    }
    return out.slice(0, 40);
}

export function extractActions(
    tenant: string,
    product: Product,
    meetingId: string,
): ActionItem[] {
    const minutes = findMinutesMarkdown(tenant, product, meetingId);
    let items: ActionItem[] = [];
    if (minutes) items = parseActionsFromMinutes(meetingId, minutes);
    if (!items.length) {
        const tr = findTranscriptForMeeting(tenant, product, meetingId);
        if (tr) items = parseActionsFromTranscript(meetingId, tr.segments);
    }
    store.set(key(tenant, meetingId), items);
    return items;
}

export function listActions(tenant: string, meetingId: string): ActionItem[] {
    return [...(store.get(key(tenant, meetingId)) || [])];
}

export function setActionCompleted(
    tenant: string,
    meetingId: string,
    actionId: string,
    completed: boolean,
): ActionItem | null {
    const list = store.get(key(tenant, meetingId)) || [];
    const item = list.find((a) => a.action_id === actionId);
    if (!item) return null;
    item.completed = !!completed;
    return item;
}

export function setActionPriority(
    tenant: string,
    meetingId: string,
    actionId: string,
    priority: ActionItem["priority"],
): ActionItem | null {
    const list = store.get(key(tenant, meetingId)) || [];
    const item = list.find((a) => a.action_id === actionId);
    if (!item) return null;
    item.priority = priority;
    return item;
}

export function exportActions(
    tenant: string,
    meetingId: string,
    format: "markdown" | "csv" = "markdown",
): string {
    const items = listActions(tenant, meetingId);
    if (format === "csv") {
        const rows = [
            "action_id,owner,action,due,priority,completed",
            ...items.map((a) =>
                [a.action_id, a.owner, csv(a.action), a.due || "", a.priority, a.completed]
                    .map(String)
                    .join(","),
            ),
        ];
        return rows.join("\n");
    }
    const lines = [
        "| Owner | Action | Due | Priority | Done |",
        "| --- | --- | --- | --- | --- |",
        ...items.map(
            (a) =>
                `| ${a.owner} | ${a.action.replace(/\|/g, "/")} | ${a.due || ""} | ${a.priority} | ${a.completed ? "yes" : "no"} |`,
        ),
    ];
    return lines.join("\n");
}

function csv(s: string): string {
    const t = String(s).replace(/"/g, '""');
    return `"${t}"`;
}

export function _resetActionsForTests(): void {
    store.clear();
}

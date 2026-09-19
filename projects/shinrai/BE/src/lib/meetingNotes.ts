/**
 * meetingNotes.ts — structured meeting understanding derived from real evidence.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE GROUNDING RULE (spec §41, and the reason this module is careful): nothing
 * here may invent an attendee, a decision, an owner, a deadline, a file or a
 * quote. Notes are DERIVED (§39) — if notes and transcript disagree, the
 * transcript wins, and notes are regenerable at any time (§43).
 *
 * Evidence precedence (§40):
 *   1. final transcript   2. observed meeting events   3. shared files
 *   4. generated notes    5. derived summaries
 *
 * Attendance comes from `meeting_participants` — OBSERVED presence — never from
 * names mentioned in conversation (§21/§26). The model is explicitly given the
 * participant list and told not to add to it.
 *
 * The model output is validated before it is persisted: anything that fails the
 * shape check is rejected rather than stored, because a malformed note that looks
 * plausible is worse than no note at all.
 */
import { llmComplete } from "./llm.ts";
import { seamComplete, type SeamNs } from "./inferenceSeam.ts";
import type { Locale } from "./prompts.ts";
import type {
    MeetingEventRow,
    MeetingParticipantRow,
    TranscriptSegmentRow,
} from "../types/shinraiDb.d.ts";

const NOTES_TIMEOUT_MS = Number(process.env.SHINRAI_NOTES_TIMEOUT_MS) || 300_000;
const MAX_TRANSCRIPT_CHARS = Number(process.env.SHINRAI_NOTES_MAX_CHARS) || 60_000;

/** A structured note. Every list may be empty — empty is a valid, honest answer. */
export interface MeetingNotes {
    summary_short: string;
    summary_detailed: string;
    topics: Array<{
        topic: string;
        summary: string;
        start_time?: number;
        end_time?: number;
    }>;
    decisions: Array<{ decision: string; start_time?: number; quote?: string }>;
    action_items: Array<{
        task: string;
        /** "Unassigned" when the transcript does not clearly assign an owner. */
        owner: string;
        /** "Not specified" when no deadline was stated. */
        deadline: string;
        status: "open";
        start_time?: number;
    }>;
    open_questions: string[];
    /** Echoed from OBSERVED presence, not from the model's reading. */
    participants: Array<{ participant_id: string; display_name: string; present: string }>;
    shared_files: Array<{ file_id: string; name: string; shared_at?: number }>;
    shared_links: Array<{ url: string; at?: number }>;
    generated_at: string;
    /** Set when the transcript was truncated for the model — an honesty flag. */
    truncated?: boolean;
}

export class NotesUngrounded extends Error {}

function fmtTime(seconds: number): string {
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
}

/** Render the transcript for the model with speaker + timestamp preserved, so a
 *  decision can cite where it came from. */
function renderTranscript(segments: TranscriptSegmentRow[]): { text: string; truncated: boolean } {
    const lines = segments.map(
        (s) => `[${fmtTime(s.start_time)}] ${s.speaker_id ?? "Speaker"}: ${s.text}`,
    );
    let text = lines.join("\n");
    let truncated = false;
    if (text.length > MAX_TRANSCRIPT_CHARS) {
        // Keep the TAIL: decisions and action items cluster at the end of meetings.
        text = text.slice(text.length - MAX_TRANSCRIPT_CHARS);
        truncated = true;
    }
    return { text, truncated };
}

const SYSTEM_EN = `You produce structured meeting notes from a verbatim transcript.

ABSOLUTE RULES — violating any of these makes the output unusable:
1. Use ONLY what the transcript states. Never invent decisions, owners, deadlines,
   attendees, files or quotes.
2. "Maybe we should…" is NOT a decision. Record a decision only when the group
   clearly settled it.
3. If a task has no clear owner, set owner to exactly "Unassigned".
4. If no deadline was stated, set deadline to exactly "Not specified".
5. Being asked to look at something is not the same as owning it. Prefer describing
   what was asked over asserting ownership.
6. Do not list attendees — the caller supplies observed attendance.
7. Timestamps must come from the [m:ss] markers in the transcript.

Reply with ONLY a JSON object, no prose and no code fence:
{"summary_short": string (2-4 sentences),
 "summary_detailed": string,
 "topics": [{"topic": string, "summary": string, "start_time": number}],
 "decisions": [{"decision": string, "start_time": number, "quote": string}],
 "action_items": [{"task": string, "owner": string, "deadline": string, "start_time": number}],
 "open_questions": [string]}
Every array may be empty. An empty array is correct when the transcript has none.`;

const SYSTEM_JA = `あなたは会議の逐語録から構造化された議事録を作成します。

厳守事項（違反した出力は使用できません）:
1. 逐語録に述べられている内容のみを使用してください。決定事項・担当者・期限・
   出席者・ファイル・引用を創作してはいけません。
2. 「〜すべきかもしれない」は決定ではありません。明確に合意された場合のみ決定とします。
3. 担当者が不明な場合は owner を厳密に "Unassigned" としてください。
4. 期限が述べられていない場合は deadline を厳密に "Not specified" としてください。
5. 確認を依頼されたことは、担当することと同じではありません。
6. 出席者は列挙しないでください（呼び出し側が実際の出席記録を提供します）。
7. タイムスタンプは逐語録の [m:ss] 表記から取得してください。

JSON オブジェクトのみを返してください（説明文やコードフェンスは不要）。`;

/** Parse the model's answer, tolerating a stray code fence. Throws when the shape
 *  is not a note — a malformed note must never be persisted. */
function parseNotes(raw: string): Record<string, unknown> {
    let text = raw.trim();
    const fence = text.match(/```(?:json)?\s*([\s\S]*?)```/);
    if (fence) text = fence[1].trim();
    const start = text.indexOf("{");
    const end = text.lastIndexOf("}");
    if (start === -1 || end <= start) throw new NotesUngrounded("model did not return JSON");
    let parsed: unknown;
    try {
        parsed = JSON.parse(text.slice(start, end + 1));
    } catch (err) {
        throw new NotesUngrounded(`model JSON invalid: ${err instanceof Error ? err.message : "?"}`);
    }
    if (typeof parsed !== "object" || parsed === null) {
        throw new NotesUngrounded("model JSON is not an object");
    }
    return parsed as Record<string, unknown>;
}

function str(v: unknown, fallback = ""): string {
    return typeof v === "string" ? v.trim() : fallback;
}
function num(v: unknown): number | undefined {
    return typeof v === "number" && Number.isFinite(v) ? v : undefined;
}
function arr(v: unknown): unknown[] {
    return Array.isArray(v) ? v : [];
}

export interface BuildNotesInput {
    meetingTitle: string;
    segments: TranscriptSegmentRow[];
    participants: MeetingParticipantRow[];
    events: MeetingEventRow[];
    sharedFiles: Array<{ file_id: string; name: string; at_time: number | null }>;
    locale?: Locale;
    /** Namespace for the Spark plane; absent → the lane this always used. */
    ns?: SeamNs;
}

/**
 * Generate structured notes. THROWS on model failure or ungrounded output so the
 * caller can keep the transcript and retry later (§44) — notes are derived, and
 * losing them is never allowed to cost the meeting record.
 */
export async function buildMeetingNotes(input: BuildNotesInput): Promise<MeetingNotes> {
    if (input.segments.length === 0) {
        throw new NotesUngrounded("no final transcript segments — nothing to ground notes in");
    }
    const { text, truncated } = renderTranscript(input.segments);
    const ja = input.locale === "ja";

    // Observed presence is stated as FACT to the model, and it is told not to
    // extend the list — this is what stops "mentioned" becoming "attended".
    const roster = input.participants.length
        ? input.participants
              .map((p) => `- ${p.display_name || p.participant_id}${p.left_at ? " (left early)" : ""}`)
              .join("\n")
        : "(no attendance was recorded)";
    const fileList = input.sharedFiles.length
        ? input.sharedFiles.map((f) => `- ${f.name}`).join("\n")
        : "(none)";

    const user = [
        `Meeting: ${input.meetingTitle}`,
        ``,
        `Observed attendance (authoritative — do not add to this list):`,
        roster,
        ``,
        `Files shared during the meeting (authoritative):`,
        fileList,
        ``,
        `Transcript:`,
        text,
    ].join("\n");

    const notesMsgs = [
        { role: "system" as const, content: ja ? SYSTEM_JA : SYSTEM_EN },
        { role: "user" as const, content: user },
    ];
    const notesOpts = { timeoutMs: NOTES_TIMEOUT_MS, json: true, maxTokens: 4096 } as const;

    const viaSeam = input.ns
        ? await seamComplete({
              surface: "meeting.notes",
              messages: notesMsgs,
              opts: { json: true, maxTokens: notesOpts.maxTokens },
              tenantId: input.ns.tenantId,
              ...(input.ns.product ? { product: input.ns.product } : {}),
              ...(input.ns.userId ? { userId: input.ns.userId } : {}),
          })
        : null;
    const answer = viaSeam?.ok ? viaSeam.text : await llmComplete(notesMsgs, notesOpts);

    const parsed = parseNotes(answer);

    // Normalize + enforce the honesty defaults regardless of what the model said.
    const actionItems = arr(parsed.action_items).map((raw) => {
        const a = (raw ?? {}) as Record<string, unknown>;
        const owner = str(a.owner);
        const deadline = str(a.deadline);
        return {
            task: str(a.task),
            // The model is instructed to use these literals; enforce them anyway so
            // an empty/hallucinated field can never read as a real assignment.
            owner: owner && owner.toLowerCase() !== "unknown" ? owner : "Unassigned",
            deadline: deadline && deadline.toLowerCase() !== "unknown" ? deadline : "Not specified",
            status: "open" as const,
            start_time: num(a.start_time),
        };
    }).filter((a) => a.task.length > 0);

    const notes: MeetingNotes = {
        summary_short: str(parsed.summary_short),
        summary_detailed: str(parsed.summary_detailed),
        topics: arr(parsed.topics)
            .map((raw) => {
                const t = (raw ?? {}) as Record<string, unknown>;
                return {
                    topic: str(t.topic),
                    summary: str(t.summary),
                    start_time: num(t.start_time),
                    end_time: num(t.end_time),
                };
            })
            .filter((t) => t.topic.length > 0),
        decisions: arr(parsed.decisions)
            .map((raw) => {
                const d = (raw ?? {}) as Record<string, unknown>;
                return { decision: str(d.decision), start_time: num(d.start_time), quote: str(d.quote) };
            })
            .filter((d) => d.decision.length > 0),
        action_items: actionItems,
        open_questions: arr(parsed.open_questions).map((q) => str(q)).filter(Boolean),
        // NOT from the model — from observed presence (§21).
        participants: input.participants.map((p) => ({
            participant_id: p.participant_id,
            display_name: p.display_name || p.participant_id,
            present: p.left_at ? `${p.joined_at} → ${p.left_at}` : `${p.joined_at} → end`,
        })),
        // NOT from the model — from the file relationship table (§32).
        shared_files: input.sharedFiles.map((f) => ({
            file_id: f.file_id,
            name: f.name,
            shared_at: f.at_time ?? undefined,
        })),
        shared_links: input.events
            .filter((e) => e.kind === "link_shared")
            .map((e) => {
                try {
                    const p = JSON.parse(e.payload || "{}") as { url?: string; at?: number };
                    return { url: str(p.url), at: num(p.at) };
                } catch {
                    return { url: "", at: undefined };
                }
            })
            .filter((l) => l.url.length > 0),
        generated_at: new Date().toISOString(),
        ...(truncated ? { truncated: true } : {}),
    };

    if (!notes.summary_short && !notes.topics.length && !notes.decisions.length) {
        // An answer with no summary and no content is not a note.
        throw new NotesUngrounded("model produced no usable content");
    }
    return notes;
}

/** Render notes as the Markdown document the UI and export use (§25/§48). */
export function notesToMarkdown(title: string, notes: MeetingNotes): string {
    const L: string[] = [`# ${title}`, ""];
    const section = (h: string, body: string[]) => {
        if (!body.length) return;
        L.push(`## ${h}`, "", ...body, "");
    };

    L.push(`## Summary`, "", notes.summary_short || "_No summary available._", "");
    if (notes.summary_detailed) L.push(notes.summary_detailed, "");

    section(
        "Participants",
        notes.participants.length
            ? notes.participants.map((p) => `- ${p.display_name} — ${p.present}`)
            : ["_No attendance was recorded._"],
    );
    section(
        "Topics",
        notes.topics.flatMap((t) => [
            `### ${t.topic}${t.start_time !== undefined ? ` (${fmtTime(t.start_time)})` : ""}`,
            "",
            t.summary,
            "",
        ]),
    );
    section(
        "Decisions",
        notes.decisions.map(
            (d) => `- ${d.decision}${d.start_time !== undefined ? ` _(${fmtTime(d.start_time)})_` : ""}`,
        ),
    );
    section(
        "Action items",
        notes.action_items.map(
            (a) => `- ${a.task} — **${a.owner}** · ${a.deadline}${a.start_time !== undefined ? ` _(${fmtTime(a.start_time)})_` : ""}`,
        ),
    );
    section("Open questions", notes.open_questions.map((q) => `- ${q}`));
    section("Files shared", notes.shared_files.map((f) => `- ${f.name}`));
    section("Links shared", notes.shared_links.map((l) => `- ${l.url}`));
    if (notes.truncated) {
        L.push("---", "", "_Notes were generated from a truncated transcript._", "");
    }
    return L.join("\n");
}

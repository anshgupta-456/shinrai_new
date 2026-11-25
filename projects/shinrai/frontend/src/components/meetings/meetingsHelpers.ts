/**
 * meetingsHelpers.ts — the Meetings page's pure decisions, kept out of the components so they can be tested.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

/** What the Assistant dock is told about the selected meeting. */
export interface DockMeeting {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
}

/**
 * The dock's page context: the selected meeting's title, time and id — never its attendees or description. An invite's
 * description is written by whoever sent it (often someone outside the company), and the dock pastes this context into the
 * person's own message; the Assistant reads the event through its calendar tool when it needs more. Without a selection,
 * today's meetings by title and time. null when there is nothing to say.
 */
export function meetingDockContext(
    selected: DockMeeting | null,
    today: ReadonlyArray<Pick<DockMeeting, "title" | "starts_at">>,
): string | null {
    const title = (t: string) => t.replace(/\s+/g, " ").trim().slice(0, 200);
    if (selected) {
        return (
            `Selected meeting: "${title(selected.title)}" (meeting_id/event_id: ${selected.event_id}), ` +
            `${selected.starts_at} – ${selected.ends_at}. Its attendees and description are in the calendar event.`
        );
    }
    if (today.length === 0) return null;
    return `Today's meetings (${today.length}): ${today.map((e) => `"${title(e.title)}" at ${e.starts_at}`).join("; ")}`;
}

/**
 * The whole transcript read from the transcript route, when it is the transcript the files row previews: longer than the
 * preview and starting with exactly its segments. null otherwise — the route answers for the MEETING, and a meeting with
 * two transcripts could answer with the other one, whose lines would then show under this one's recording.
 */
export function fullTranscriptFor<T extends { start: number; text: string }>(
    preview: ReadonlyArray<{ start: number; text: string }>,
    full: readonly T[],
): T[] | null {
    if (full.length <= preview.length) return null;
    for (let i = 0; i < preview.length; i += 1) {
        if (full[i]!.start !== preview[i]!.start || full[i]!.text !== preview[i]!.text) return null;
    }
    return [...full];
}

/** "Showing 80 of 312 segments" when only part of a transcript is on screen; null when all of it is. */
export function transcriptPartialNote(shown: number, total: number, locale: "ja" | "en"): string | null {
    if (!(total > shown)) return null;
    return locale === "ja"
        ? `全${total}件中${shown}件のセグメントを表示しています`
        : `Showing ${shown} of ${total} segments`;
}

/**
 * What the person is told when the server made no approval draft for the minutes. Minutes too long for one signed draft
 * (`draft_error: "minutes_too_long"`) can never be sent by trying again, so that one says what can be done instead.
 */
export function minutesDraftErrorMessage(draftError: string | null, locale: "ja" | "en"): string {
    if (draftError === "minutes_too_long") {
        return locale === "ja"
            ? "議事録が長すぎるため、承認に回せません。メモを短くするか別のテンプレートで再生成するか、「Markdownを保存」で書き出してください。"
            : "These minutes are too long to send for approval in one piece. Generate them again with shorter notes or another template, or save them with Export Markdown.";
    }
    return locale === "ja"
        ? "議事録の承認ドラフトを作成できませんでした。もう一度お試しください。"
        : "The minutes could not be prepared for approval. Please try again.";
}

/** A files row as the Meetings page reads it (lib/coreClient.ts FileRow). */
export interface MeetingFileRow {
    file_id: string;
    name: string;
    kind: string;
    created_at: string;
    meta: string;
}

/**
 * What an activity line ("Minutes saved: …", "Recording uploaded: …") calls a meeting file: the title of the meeting it
 * belongs to, as the page lists it. A file's own name is an internal one ("minutes:gmeet-tcg-jbwk-bqv-2026-11-23",
 * "meet-tcg-jbwk-bqv-2026-11-23.webm") and was printed as it was. The file name stays the fallback for a file whose
 * meeting the page does not list.
 */
export function activityName(row: MeetingFileRow, titles: ReadonlyMap<string, string>): string {
    let id = "";
    try {
        const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        if (typeof meta.meeting_id === "string") id = meta.meeting_id;
    } catch {
        /* no meeting known: the file's own name */
    }
    const title = id ? (titles.get(id) ?? "").trim() : "";
    return title || row.name;
}

/** A meeting the page can list and open (the shape of a calendar event, lib/coreClient.ts CalendarEventSummary). */
export interface ListedMeeting {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    attendees: string[];
    description: string;
    status: string;
    meet_url: string;
}

/**
 * Meetings that exist only through their files: a Meet the recorder extension recorded, or a Google Meet transcript, that
 * matched no calendar event (filed under `gmeet-<code>-<day>`), and a calendar meeting outside the page's ±14-day window.
 * The page listed calendar events only, so their recordings, transcripts and minutes could not be opened from it at all.
 * One entry per meeting id that holds a shown recording, transcript or minutes and is not a calendar event the page
 * already has (nor the instant-meeting workspace, which has its own entry). Newest first.
 */
export function recordedOnlyMeetings(
    files: readonly MeetingFileRow[],
    knownIds: ReadonlySet<string>,
    opts: { locale: "ja" | "en"; adhocId: string },
): ListedMeeting[] {
    const byMeeting = new Map<string, { first: string; title: string; code: string; durationS: number }>();
    for (const row of files) {
        if (row.kind !== "recording" && row.kind !== "transcript" && row.kind !== "minutes") continue;
        let meta: Record<string, unknown> = {};
        try {
            meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
        } catch {
            continue;
        }
        const id = typeof meta.meeting_id === "string" ? meta.meeting_id : "";
        if (!id || id === opts.adhocId || knownIds.has(id) || meta.superseded === true) continue;
        const startedAt = typeof meta.started_at === "string" && !Number.isNaN(Date.parse(meta.started_at)) ? meta.started_at : row.created_at;
        const entry = byMeeting.get(id) ?? { first: startedAt, title: "", code: "", durationS: 0 };
        if (startedAt && (!entry.first || startedAt < entry.first)) entry.first = startedAt;
        // A Google transcript names its calendar title; the extension's and an upload's carry their file name.
        if (row.kind === "transcript" && typeof meta.title === "string" && meta.title.trim() && !entry.title) entry.title = meta.title.trim();
        if (typeof meta.meet_code === "string" && /^[a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4}$/.test(meta.meet_code)) entry.code = meta.meet_code;
        if (typeof meta.duration_s === "number" && meta.duration_s > entry.durationS) entry.durationS = meta.duration_s;
        byMeeting.set(id, entry);
    }
    const out: ListedMeeting[] = [];
    for (const [id, e] of byMeeting) {
        const gmeet = /^gmeet-([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})-(\d{4}-\d{2}-\d{2})$/.exec(id);
        const code = e.code || gmeet?.[1] || "";
        // A Meet with no calendar event is named after its Meet code; a file name like "meet-abc-…" says nothing more.
        const title =
            gmeet || !e.title || /^meet-[a-z-]+-\d{4}-\d{2}-\d{2}$/.test(e.title)
                ? `Google Meet ${code || id}`.trim()
                : e.title;
        const start = Date.parse(e.first);
        const startsAt = Number.isNaN(start) ? new Date(0).toISOString() : new Date(start).toISOString();
        const endsAt = new Date((Number.isNaN(start) ? 0 : start) + Math.max(60, Math.round(e.durationS)) * 1000).toISOString();
        out.push({
            event_id: id,
            title: title.slice(0, 200),
            starts_at: startsAt,
            ends_at: endsAt,
            location: "",
            attendees: [],
            description: opts.locale === "ja" ? "録音・文字起こしから見つかった会議" : "Found from its recording or transcript",
            status: "confirmed",
            meet_url: code ? `https://meet.google.com/${code}` : "",
        });
    }
    return out.sort((a, b) => b.starts_at.localeCompare(a.starts_at));
}

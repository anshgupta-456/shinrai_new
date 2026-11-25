/**
 * meetTranscripts.ts — bring Google Meet's own transcripts into SHINRAI, automatically.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * When a Google Workspace meeting is transcribed (Meet's "Transcripts" feature, Business Standard and above), Google keeps
 * the transcript as structured ENTRIES: who spoke, what they said, when. The Meet REST API returns them
 * (conferenceRecords → transcripts → entries, scope `meetings.space.readonly`), and the participants list names each
 * speaker. This module pulls those entries for meetings that ended recently and stores them exactly as a recording SHINRAI
 * transcribed itself would be stored (a `transcript` row + TranscriptIR blob, then the Brain), attached to the calendar event
 * the meeting belongs to — so the Meetings page, minutes, search and the Assistant all work on it unchanged.
 *
 * What it does NOT do: it never joins a meeting, never records, never sends anything to Google. It reads what Google already
 * holds for meetings the owner was in. A meeting that Google did not transcribe (a personal Gmail account, transcription
 * off) has nothing to import; for those the Meetings page records the Meet tab in the browser and SHINRAI's own on-prem
 * speech recognition transcribes it (lib/meetingCapture.ts in the frontend).
 *
 * Fail-soft, read-only, idempotent: a transcript already imported is never imported twice; a missing permission or a Meet
 * API that is not enabled is reported as a status the UI can explain, and retried rarely.
 */

import type { Product } from "../product.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import { putBlob, readBlob } from "../blobStore.ts";
import { getGoogleAccessToken } from "./client.ts";
import { isPublicMailDomain } from "./correspondents.ts";

export const MEET_SCOPE = "https://www.googleapis.com/auth/meetings.space.readonly";

// Test seam: the test points this at a local fake (never set in production).
const meetBase = () => (process.env.SHINRAI_MEET_API_BASE || "https://meet.googleapis.com").replace(/\/+$/, "");

export type MeetImportState =
    | "ok" // checked; nothing new, or imported what there was
    | "not_connected" // no Google account on this mailbox
    | "needs_permission" // connected before the Meet permission was asked for: reconnect Google
    | "api_disabled" // the Google Cloud project has not enabled the Google Meet REST API
    | "unavailable" // Google refused for another reason (an account without Meet transcripts, a network error)
    | "personal_account" // a personal Gmail-type account: Google never transcribes its meetings (the recorder extension does)
    | "off"; // SHINRAI_MEET_IMPORT=0

export interface MeetImportStatus {
    state: MeetImportState;
    checked_at: string | null;
    imported_total: number;
    last_imported: { title: string; meeting_id: string; at: string }[];
    message?: string;
}

// ── Meet API (thin, paginated) ────────────────────────────────────────────────────────────────────────────────────────

export class MeetApiError extends Error {
    readonly status: number;
    readonly reason: string;
    constructor(status: number, reason: string, message: string) {
        super(message);
        this.name = "MeetApiError";
        this.status = status;
        this.reason = reason;
    }
}

async function meetGet<T>(token: string, path: string, params: Record<string, string> = {}): Promise<T> {
    const url = new URL(`${meetBase()}/v2/${path.replace(/^\/+/, "")}`);
    for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(30_000) });
    if (!res.ok) {
        const body = await res.text().catch(() => "");
        let reason = "";
        let message = "";
        try {
            const e = JSON.parse(body)?.error;
            reason = String(e?.details?.[0]?.reason ?? e?.errors?.[0]?.reason ?? e?.status ?? "");
            message = String(e?.message ?? "");
        } catch {
            /* not JSON */
        }
        throw new MeetApiError(res.status, reason, `Meet API ${res.status} ${reason} ${message}`.trim().slice(0, 300));
    }
    return (await res.json()) as T;
}

async function listAll<T>(token: string, path: string, key: string, params: Record<string, string> = {}, cap = 2000): Promise<T[]> {
    const out: T[] = [];
    let pageToken = "";
    for (let page = 0; page < 50 && out.length < cap; page++) {
        const data = await meetGet<Record<string, unknown>>(token, path, { pageSize: "100", ...params, ...(pageToken ? { pageToken } : {}) });
        out.push(...((data[key] as T[] | undefined) ?? []));
        pageToken = typeof data.nextPageToken === "string" ? data.nextPageToken : "";
        if (!pageToken) break;
    }
    return out;
}

export interface ConferenceRecord {
    name: string; // conferenceRecords/{id}
    startTime?: string;
    endTime?: string;
    space?: string; // spaces/{id}
}
export interface TranscriptResource {
    name: string;
    state?: string;
    startTime?: string;
    endTime?: string;
}
export interface TranscriptEntry {
    participant?: string;
    text?: string;
    languageCode?: string;
    startTime?: string;
    endTime?: string;
}
export interface ParticipantResource {
    name: string;
    signedinUser?: { displayName?: string; user?: string };
    anonymousUser?: { displayName?: string };
    phoneUser?: { displayName?: string };
}

// ── pure: entries → the transcript SHINRAI stores ─────────────────────────────────────────────────────────────────────

export interface ImportedSegment {
    start: number;
    end: number;
    speaker: string;
    text: string;
}

/**
 * A participant's display name; "Speaker N" (in order of first appearance) when Google gives none. Only a signed-in
 * participant's name is their account's: a guest typed theirs at the door and a phone caller's is whatever the dial-in
 * shows, so those are marked " (guest)" / " (phone)" — a guest who types a colleague's name is never credited as that
 * colleague, and never merged with them, in the transcript, the minutes or the Brain.
 */
export function participantNames(participants: readonly ParticipantResource[]): Map<string, string> {
    const out = new Map<string, string>();
    for (const p of participants) {
        const signedIn = (p.signedinUser?.displayName || "").trim().slice(0, 120);
        const guest = (p.anonymousUser?.displayName || "").trim().slice(0, 120);
        const phone = (p.phoneUser?.displayName || "").trim().slice(0, 120);
        const name = signedIn || (guest ? `${guest} (guest)` : phone ? `${phone} (phone)` : "");
        if (p.name && name) out.set(p.name, name);
    }
    return out;
}

/**
 * Google's entries → timed, named segments (seconds from the start of the meeting), in time order. Empty texts are dropped;
 * a speaker Google did not name is "Speaker 1", "Speaker 2" ... by order of appearance, so the transcript reads the same
 * way a diarised recording does.
 */
export function segmentsFromEntries(
    entries: readonly TranscriptEntry[],
    names: ReadonlyMap<string, string>,
    meetingStartIso: string | undefined,
): { segments: ImportedSegment[]; speakers: string[]; language: string; duration_s: number; full_text: string } {
    const t0Candidates = [Date.parse(meetingStartIso ?? ""), ...entries.map((e) => Date.parse(e.startTime ?? ""))].filter(Number.isFinite);
    const t0 = t0Candidates.length > 0 ? Math.min(...t0Candidates) : 0;
    const unnamed = new Map<string, string>();
    const speakerOf = (participant: string | undefined): string => {
        const key = participant ?? "";
        const named = names.get(key);
        if (named) return named;
        if (!unnamed.has(key)) unnamed.set(key, `Speaker ${unnamed.size + 1}`);
        return unnamed.get(key)!;
    };
    const rows = entries
        .map((e, i) => ({ e, i, at: Date.parse(e.startTime ?? "") }))
        .filter(({ e }) => (e.text ?? "").trim() !== "")
        .sort((a, b) => (Number.isFinite(a.at) && Number.isFinite(b.at) && a.at !== b.at ? a.at - b.at : a.i - b.i));
    const segments: ImportedSegment[] = rows.map(({ e }) => {
        const s = Date.parse(e.startTime ?? "");
        const en = Date.parse(e.endTime ?? "");
        const start = Number.isFinite(s) ? Math.max(0, (s - t0) / 1000) : 0;
        const end = Number.isFinite(en) ? Math.max(start, (en - t0) / 1000) : start;
        return { start: Math.round(start * 100) / 100, end: Math.round(end * 100) / 100, speaker: speakerOf(e.participant), text: (e.text ?? "").trim() };
    });
    const speakers = [...new Set(segments.map((s) => s.speaker))];
    // The language most of the speech is in (BCP 47 → the base tag SHINRAI uses: "ja", "en" ...).
    const langCount = new Map<string, number>();
    for (const { e } of rows) {
        const base = (e.languageCode ?? "").split("-")[0]!.toLowerCase();
        if (base) langCount.set(base, (langCount.get(base) ?? 0) + (e.text ?? "").length);
    }
    const language = [...langCount.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
    const duration_s = segments.length > 0 ? Math.max(...segments.map((s) => s.end)) : 0;
    const full_text = segments.map((s) => `${s.speaker}: ${s.text}`).join("\n");
    return { segments, speakers, language, duration_s, full_text };
}

/** "abc-mnop-xyz" out of a Meet link ("https://meet.google.com/abc-mnop-xyz?authuser=0"); "" when there is none. */
export function meetingCodeOf(url: string | undefined): string {
    const m = /meet\.google\.com\/([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})/i.exec(url ?? "");
    return m ? m[1]!.toLowerCase() : "";
}

export interface CalendarCandidate {
    event_id: string;
    title: string;
    starts_at: string;
    meet_url?: string;
    /**
     * The Meet link is Google's own conference link of the event (hangoutLink / conferenceData), which only Google issues —
     * not one written into the invite's text (its location or description), where anyone who sends an invite can paste
     * any meeting's link. Unknown (absent) counts as not.
     */
    meet_link_from_conference?: boolean;
}

/**
 * The calendar event this conference belongs to: the same Meet code, and the closest start time within 12 hours (a
 * recurring meeting reuses its code every week). null when none matches.
 *
 * When more than one event in that window carries the code, only one whose link is Google's own conference link can be
 * it: an outsider's invite with an internal meeting's Meet link pasted into it would otherwise be given that meeting's
 * transcript (or its recording) whenever it starts closer in time. When that does not tell them apart, none is chosen —
 * the transcript keeps its own gmeet-<code>-<day> meeting id instead of joining an event that may not be its own.
 */
export function matchCalendarEvent(code: string, startIso: string | undefined, events: readonly CalendarCandidate[]): CalendarCandidate | null {
    if (!code) return null;
    const at = Date.parse(startIso ?? "");
    const inWindow: { ev: CalendarCandidate; gap: number }[] = [];
    for (const ev of events) {
        if (meetingCodeOf(ev.meet_url) !== code) continue;
        const gap = Number.isFinite(at) ? Math.abs(Date.parse(ev.starts_at) - at) : 0;
        if (gap <= 12 * 3_600_000) inWindow.push({ ev, gap });
    }
    const pool = inWindow.length > 1 ? inWindow.filter((c) => c.ev.meet_link_from_conference === true) : inWindow;
    let best: CalendarCandidate | null = null;
    let bestGap = Number.POSITIVE_INFINITY;
    for (const { ev, gap } of pool) {
        if (gap < bestGap) {
            best = ev;
            bestGap = gap;
        }
    }
    return best;
}

// ── the import ───────────────────────────────────────────────────────────────────────────────────────────────────────

export interface StoredTranscriptInput {
    tenant: string;
    product: Product;
    meetingId: string;
    title: string;
    language: string;
    duration_s: number;
    speakers: string[];
    segments: ImportedSegment[];
    full_text: string;
    source: { conference: string; transcript: string; meeting_code: string; started_at?: string };
}

export interface MeetImportDeps {
    token(): Promise<string>;
    scopes(): string | null; // null = no Google account
    calendarEvents(fromIso: string, toIso: string): CalendarCandidate[];
    alreadyImported(transcriptName: string): boolean;
    store(input: StoredTranscriptInput): Promise<{ meeting_id: string }>;
    now(): Date;
}

/** How far back to look for ended meetings (days): SHINRAI_MEET_IMPORT_DAYS, default 7. */
export function meetImportDays(env: NodeJS.ProcessEnv = process.env): number {
    const n = Math.floor(Number(env.SHINRAI_MEET_IMPORT_DAYS));
    return Number.isFinite(n) && n > 0 ? Math.min(n, 60) : 7;
}

/**
 * Import the transcripts of meetings that ended in the last `days` days and are not imported yet. Returns the status the
 * UI shows. Never throws.
 */
export async function importMeetTranscriptsWith(deps: MeetImportDeps, opts: { days?: number } = {}): Promise<MeetImportStatus & { imported: number }> {
    const nowIso = deps.now().toISOString();
    const base = { checked_at: nowIso, imported_total: 0, last_imported: [] as MeetImportStatus["last_imported"] };
    const scopes = deps.scopes();
    if (scopes === null) return { ...base, state: "not_connected", imported: 0 };
    if (!scopes.split(/\s+/).includes(MEET_SCOPE)) return { ...base, state: "needs_permission", imported: 0 };
    let token: string;
    try {
        token = await deps.token();
    } catch (err) {
        return { ...base, state: "unavailable", imported: 0, message: (err as Error).message?.slice(0, 200) };
    }
    const days = opts.days ?? meetImportDays();
    const since = new Date(deps.now().getTime() - days * 86_400_000).toISOString();
    const imported: MeetImportStatus["last_imported"] = [];
    try {
        const records = await listAll<ConferenceRecord>(token, "conferenceRecords", "conferenceRecords", { filter: `end_time>="${since}"` }, 200);
        const events = deps.calendarEvents(new Date(Date.parse(since) - 86_400_000).toISOString(), nowIso);
        for (const record of records) {
            if (!record.endTime) continue; // still running
            const transcripts = await listAll<TranscriptResource>(token, `${record.name}/transcripts`, "transcripts");
            const ready = transcripts.filter((t) => t.state !== "STARTED" && !deps.alreadyImported(t.name));
            if (ready.length === 0) continue;
            const participants = await listAll<ParticipantResource>(token, `${record.name}/participants`, "participants");
            const names = participantNames(participants);
            let code = "";
            if (record.space) {
                try {
                    const space = await meetGet<{ meetingCode?: string; meetingUri?: string }>(token, record.space);
                    code = (space.meetingCode ?? meetingCodeOf(space.meetingUri)).toLowerCase();
                } catch {
                    /* the space may be gone: the transcript is still imported, just not matched to an event */
                }
            }
            const event = matchCalendarEvent(code, record.startTime, events);
            for (const t of ready) {
                const entries = await listAll<TranscriptEntry>(token, `${t.name}/entries`, "transcriptEntries");
                const built = segmentsFromEntries(entries, names, record.startTime);
                if (built.segments.length === 0) continue; // nothing said yet (the file is still being made): next time
                const day = (record.startTime ?? nowIso).slice(0, 10);
                const meetingId = event?.event_id ?? `gmeet-${code || record.name.split("/").pop()}-${day}`.slice(0, 120);
                const title = event?.title || `Google Meet ${code || ""} ${day}`.replace(/\s+/g, " ").trim();
                const stored = await deps.store({
                    tenant: "",
                    product: "corporate",
                    meetingId,
                    title,
                    language: built.language,
                    duration_s: built.duration_s,
                    speakers: built.speakers,
                    segments: built.segments,
                    full_text: built.full_text,
                    source: { conference: record.name, transcript: t.name, meeting_code: code, ...(record.startTime ? { started_at: record.startTime } : {}) },
                });
                imported.push({ title, meeting_id: stored.meeting_id, at: nowIso });
            }
        }
    } catch (err) {
        if (err instanceof MeetApiError) {
            const disabled = err.status === 403 && /SERVICE_DISABLED|accessNotConfigured|has not been used|is disabled/i.test(`${err.reason} ${err.message}`);
            const scope = err.status === 403 && /insufficient|ACCESS_TOKEN_SCOPE_INSUFFICIENT|scope/i.test(`${err.reason} ${err.message}`);
            const state: MeetImportState = disabled ? "api_disabled" : scope ? "needs_permission" : "unavailable";
            return { ...base, state, imported: imported.length, last_imported: imported, message: err.message };
        }
        return { ...base, state: "unavailable", imported: imported.length, last_imported: imported, message: (err as Error).message?.slice(0, 200) };
    }
    return { ...base, state: "ok", imported: imported.length, last_imported: imported };
}

// ── per-mailbox status + pacing (in memory: recomputed on the next tick after a restart) ─────────────────────────────

const statuses = new Map<string, MeetImportStatus>();
const lastRun = new Map<string, number>();

/** Minutes between checks: 10 when it works; 60 after a permission / API problem (nothing changes until a person acts). */
function intervalMs(state: MeetImportState | undefined): number {
    return state === "ok" || state === undefined ? 10 * 60_000 : 60 * 60_000;
}

/**
 * The connected Google account is a personal one (gmail.com and the like): Google Meet never makes transcripts for its
 * meetings, so there is nothing to import — those meetings are recorded by the Meet-recorder extension instead. A Workspace
 * address (the company's own domain) is not.
 */
export function connectedAccountIsPersonal(tenant: string, product: Product): boolean {
    try {
        const email = openCredentialStore(tenant, product).getGoogleAccount()?.email ?? "";
        const domain = email.split("@")[1] ?? "";
        return domain !== "" && isPublicMailDomain(domain);
    } catch {
        return false;
    }
}

export function meetImportStatus(tenant: string, product: Product): MeetImportStatus {
    const known = statuses.get(`${tenant}:${product}`);
    if (known) return known;
    if (process.env.SHINRAI_MEET_IMPORT === "0") return { state: "off", checked_at: null, imported_total: 0, last_imported: [] };
    return { state: connectedAccountIsPersonal(tenant, product) ? "personal_account" : "ok", checked_at: null, imported_total: 0, last_imported: [] };
}

/** For tests. */
export function forgetMeetImportState(): void {
    statuses.clear();
    lastRun.clear();
}

/** The mailbox's calendar events between two instants, as the importer and the recorder match them (by their Meet link). */
export function meetCalendarCandidates(tenant: string, product: Product, fromIso: string, toIso: string): CalendarCandidate[] {
    try {
        return openMirrorStore(tenant, product)
            .listCalendarEvents(fromIso, toIso)
            .map((e) => {
                let meet_url: string | undefined;
                let description = "";
                try {
                    const meta = JSON.parse(e.meta || "{}") as { meet_url?: unknown; description?: unknown };
                    if (typeof meta.meet_url === "string") meet_url = meta.meet_url;
                    if (typeof meta.description === "string") description = meta.description;
                } catch {
                    /* no meta */
                }
                // The link is read from hangoutLink / conferenceData first and from the invite's text only after them
                // (lib/google/meet.ts extractGoogleMeetUrl). A link taken from the text has its code in that text, so a code
                // found nowhere in the location or description came from Google's conference data. One that is in the
                // text may have come from either, and is not trusted to tell two events apart.
                const code = meetingCodeOf(meet_url);
                const inText = code !== "" && `${e.location ?? ""}\n${description}`.toLowerCase().includes(code);
                return {
                    event_id: e.event_id,
                    title: e.title,
                    starts_at: e.starts_at,
                    ...(meet_url ? { meet_url, meet_link_from_conference: code !== "" && !inText } : {}),
                };
            });
    } catch {
        return [];
    }
}

// ── transcripts the person deleted (kept so the import does not bring them back) ─────────────────────────────────────
// A small list beside the namespace's blobs, not a row: a marker row would show up wherever transcripts are listed.

const DELETED_BLOB = "meet_import_deleted";
const DELETED_EXT = ".json";
/** Far more than the import window (meetImportDays, at most 60 days) can hold; the oldest names go first. */
const DELETED_MAX = 2000;

function deletedNames(tenant: string, product: Product): string[] {
    try {
        const raw = readBlob(tenant, product, DELETED_BLOB, DELETED_EXT);
        const parsed: unknown = raw ? JSON.parse(raw.toString("utf8")) : [];
        return Array.isArray(parsed) ? parsed.filter((n): n is string => typeof n === "string") : [];
    } catch {
        return [];
    }
}

/**
 * A file row was deleted (routes/files.ts): when it was an imported Google Meet transcript, remember its Google name
 * (`conferenceRecords/…/transcripts/…`) so the import never brings it back. Any other row is ignored.
 */
export function rememberDeletedMeetTranscript(tenant: string, product: Product, row: { kind: string; meta: string }): void {
    if (row.kind !== "transcript") return;
    let transcriptName = "";
    try {
        const meta = JSON.parse(row.meta || "{}") as { source?: unknown; google_transcript?: unknown };
        if (meta.source === "google_meet" && typeof meta.google_transcript === "string") transcriptName = meta.google_transcript;
    } catch {
        return;
    }
    if (!transcriptName) return;
    try {
        const names = deletedNames(tenant, product).filter((n) => n !== transcriptName);
        names.push(transcriptName);
        putBlob(tenant, product, DELETED_BLOB, DELETED_EXT, Buffer.from(JSON.stringify(names.slice(-DELETED_MAX)), "utf8"));
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[meet-import] could not remember a deleted transcript (${tenant}/${product}):`, err);
    }
}

/** True when the person deleted this Google Meet transcript after it was imported. */
export function meetTranscriptDeleted(tenant: string, product: Product, transcriptName: string): boolean {
    return transcriptName !== "" && deletedNames(tenant, product).includes(transcriptName);
}

/** Where imported transcripts go (routes/meetings.ts meetTranscriptWriter: the same store a recording's transcript uses). */
export interface MeetTranscriptWriter {
    alreadyImported(transcriptName: string): boolean;
    store(input: StoredTranscriptInput): Promise<{ meeting_id: string }>;
}

/**
 * The mailbox's import, paced (every 10 minutes; hourly after a permission problem) unless `force`. Corporate only. Never
 * throws. The writer is injected (routes/meetings.ts) to keep this module free of the route's storage.
 */
export async function importMeetTranscripts(
    tenant: string,
    product: Product,
    writer: MeetTranscriptWriter,
    opts: { force?: boolean; now?: () => Date } = {},
): Promise<MeetImportStatus> {
    const key = `${tenant}:${product}`;
    const now = opts.now ?? (() => new Date());
    if (process.env.SHINRAI_MEET_IMPORT === "0" || product !== "corporate") {
        return { state: "off", checked_at: null, imported_total: 0, last_imported: [] };
    }
    const prior = statuses.get(key);
    if (!opts.force && now().getTime() - (lastRun.get(key) ?? 0) < intervalMs(prior?.state)) return meetImportStatus(tenant, product);
    lastRun.set(key, now().getTime());
    // A personal account has no Meet transcripts to read: say so instead of asking Google every ten minutes.
    if (connectedAccountIsPersonal(tenant, product)) {
        const status: MeetImportStatus = {
            state: "personal_account",
            checked_at: now().toISOString(),
            imported_total: prior?.imported_total ?? 0,
            last_imported: prior?.last_imported ?? [],
        };
        statuses.set(key, status);
        return status;
    }
    const result = await importMeetTranscriptsWith({
        token: async () => (await getGoogleAccessToken(tenant, product)).accessToken,
        scopes: () => {
            try {
                return openCredentialStore(tenant, product).getGoogleAccount()?.scopes ?? null;
            } catch {
                return null;
            }
        },
        calendarEvents: (fromIso, toIso) => meetCalendarCandidates(tenant, product, fromIso, toIso),
        alreadyImported: (name) => writer.alreadyImported(name),
        store: (input) => writer.store({ ...input, tenant, product }),
        now,
    });
    const status: MeetImportStatus = {
        state: result.state,
        checked_at: result.checked_at,
        imported_total: (prior?.imported_total ?? 0) + result.imported,
        last_imported: [...result.last_imported, ...(prior?.last_imported ?? [])].slice(0, 10),
        ...(result.message ? { message: result.message } : {}),
    };
    statuses.set(key, status);
    if (result.imported > 0) {
        // eslint-disable-next-line no-console
        console.log(`[meet-import] ${key}: imported ${result.imported} Google Meet transcript(s)`);
    }
    return status;
}

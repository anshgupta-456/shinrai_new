/**
 * meetingSpeaker.ts — display names for captions / minutes.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Names come from the authenticated principal (this client's microphone) or from
 * operator-supplied speaker overrides. Never invent a person who was not observed.
 */
import { applySpeakerNames, type TranscriptSegment } from "./meetingMinutes.ts";
import type { Locale } from "./prompts.ts";

export const SPEAKER_DISPLAY_NAME_MAX = 80;

export type SpeakerOverrideMap = Record<string, { display_name: string | null }>;

export function humanizeSpeakerName(raw: string): string {
    const trimmed = raw.trim();
    if (!trimmed) return "";
    if (trimmed.includes("@")) return trimmed.split("@")[0] ?? "";
    return trimmed;
}

export function speakerIsSaying(name: string, locale: Locale): string {
    const n = name.trim();
    if (!n) return locale === "ja" ? "話者" : "Speaker";
    return locale === "ja" ? `${n} が話しています` : `${n} is saying`;
}

function isPlainObject(raw: unknown): raw is Record<string, unknown> {
    return Boolean(raw) && typeof raw === "object" && !Array.isArray(raw);
}

function cleanDisplayName(raw: unknown, speakerId: string): string | null {
    if (typeof raw !== "string") return null;
    const cleaned = raw.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, SPEAKER_DISPLAY_NAME_MAX).trim();
    if (!cleaned || cleaned === speakerId) return null;
    return cleaned;
}

/** Merge an operator PATCH into known diarization ids. Unknown keys are dropped. */
export function mergeSpeakerOverrides(
    speakers: string[],
    current: SpeakerOverrideMap | undefined,
    patch: unknown,
): SpeakerOverrideMap {
    const known = speakers.map(String).filter(Boolean);
    const out: SpeakerOverrideMap = {};
    for (const id of known) {
        out[id] = { display_name: current?.[id]?.display_name?.trim() || null };
    }
    if (!isPlainObject(patch)) return out;
    for (const id of known) {
        if (!Object.prototype.hasOwnProperty.call(patch, id)) continue;
        out[id] = { display_name: cleanDisplayName(patch[id], id) };
    }
    return out;
}

export function speakerOverrideNameMap(overrides: SpeakerOverrideMap | undefined | null): Record<string, string> {
    const out: Record<string, string> = {};
    if (!overrides) return out;
    for (const [id, row] of Object.entries(overrides)) {
        const n = row?.display_name?.trim();
        if (n) out[id] = n;
    }
    return out;
}

/** Calendar attendees / emails as label suggestions — never auto-applied. */
export function speakerNameSuggestions(raw: string[]): string[] {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const item of raw) {
        if (typeof item !== "string") continue;
        const n = humanizeSpeakerName(item);
        const key = n.toLowerCase();
        if (!n || seen.has(key)) continue;
        seen.add(key);
        out.push(n);
    }
    return out.slice(0, 24);
}

export function namedSegmentsForMinutes(
    segments: TranscriptSegment[],
    overrides: SpeakerOverrideMap | undefined | null,
): TranscriptSegment[] {
    return applySpeakerNames(segments, speakerOverrideNameMap(overrides));
}

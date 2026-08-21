/**
 * meetingTranscript.ts — TranscriptIR blob helpers (architecture M1 additive).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Normative: docs/architecture/meetings/irs.md · data-model.md
 * Persist full segments as blob transcript_v1.json; SQLite meta holds pointer + preview.
 */
import { createHash, randomUUID } from "node:crypto";
import type { Product } from "./product.ts";
import { putBlob, readBlob } from "./blobStore.ts";
import type { TranscriptSegment } from "./meetingMinutes.ts";
import { mergeSpeakerOverrides, type SpeakerOverrideMap } from "./meetingSpeaker.ts";

export const TRANSCRIPT_IR_SCHEMA = "shinrai.transcript_ir/v1";
export const TRANSCRIPT_BLOB_EXT = ".json";
/** Preview segments kept inline for fast UI when blob is present. */
export const META_PREVIEW_SEGMENTS = 80;

export type TranscriptIrSegment = TranscriptSegment & {
    segment_id: string;
    confidence: number | null;
};

export type TranscriptIR = {
    schema_version: typeof TRANSCRIPT_IR_SCHEMA;
    meeting_id: string;
    run_id: string;
    language: string;
    duration_s: number;
    diarization: string;
    asr_model: string;
    speaker_model: string | null;
    speakers: string[];
    segments: TranscriptIrSegment[];
    full_text: string;
    speaker_overrides: Record<string, { display_name: string | null }>;
};

export type TranscriptMeta = {
    meeting_id: string;
    language: string;
    model: string;
    diarization: string;
    speakers: string[];
    duration_s: number;
    segment_count: number;
    transcript_blob: string;
    transcript_blob_ext: typeof TRANSCRIPT_BLOB_EXT;
    transcript_content_hash: string;
    schema_version: typeof TRANSCRIPT_IR_SCHEMA;
    speaker_overrides: Record<string, { display_name: string | null }>;
    /** Dual-read preview — full segments live in the blob. */
    segments: TranscriptSegment[];
};

export function buildTranscriptIR(input: {
    meetingId: string;
    runId?: string;
    language: string;
    duration_s: number;
    diarization: string;
    asr_model: string;
    speakers: string[];
    segments: TranscriptSegment[];
    full_text: string;
}): TranscriptIR {
    const speakers = Array.isArray(input.speakers) ? input.speakers.map(String) : [];
    const segments: TranscriptIrSegment[] = (input.segments || []).map((seg, i) => ({
        segment_id: `seg_${String(i + 1).padStart(5, "0")}`,
        start: Number(seg.start) || 0,
        end: Number(seg.end) || 0,
        speaker: String(seg.speaker || "UNKNOWN"),
        text: String(seg.text || ""),
        confidence: null,
    }));
    const overrides: TranscriptIR["speaker_overrides"] = {};
    for (const sp of speakers) {
        overrides[sp] = { display_name: null };
    }
    return {
        schema_version: TRANSCRIPT_IR_SCHEMA,
        meeting_id: input.meetingId,
        run_id: input.runId || `run_${randomUUID().replace(/-/g, "").slice(0, 16)}`,
        language: input.language || "und",
        duration_s: Number(input.duration_s) || 0,
        diarization: input.diarization || "unavailable",
        asr_model: input.asr_model || "unknown",
        speaker_model: input.diarization === "on" || input.diarization === "sherpa-onnx" ? "sherpa-onnx" : null,
        speakers,
        segments,
        full_text: input.full_text || "",
        speaker_overrides: overrides,
    };
}

export function hashTranscriptIR(ir: TranscriptIR): string {
    return createHash("sha256").update(JSON.stringify(ir), "utf8").digest("hex");
}

/** Persist TranscriptIR blob; returns meta fields for the files row. */
export function persistTranscriptBlob(
    tenant: string,
    product: Product,
    transcriptFileId: string,
    ir: TranscriptIR,
): TranscriptMeta {
    const bytes = Buffer.from(JSON.stringify(ir), "utf8");
    putBlob(tenant, product, transcriptFileId, TRANSCRIPT_BLOB_EXT, bytes);
    const hash = hashTranscriptIR(ir);
    return {
        meeting_id: ir.meeting_id,
        language: ir.language,
        model: ir.asr_model,
        diarization: ir.diarization,
        speakers: ir.speakers,
        duration_s: ir.duration_s,
        segment_count: ir.segments.length,
        transcript_blob: transcriptFileId,
        transcript_blob_ext: TRANSCRIPT_BLOB_EXT,
        transcript_content_hash: hash,
        schema_version: TRANSCRIPT_IR_SCHEMA,
        speaker_overrides: ir.speaker_overrides,
        segments: ir.segments.slice(0, META_PREVIEW_SEGMENTS).map((s) => ({
            start: s.start,
            end: s.end,
            speaker: s.speaker,
            text: s.text,
        })),
    };
}

export function loadTranscriptIR(
    tenant: string,
    product: Product,
    meta: Record<string, unknown>,
): TranscriptIR | null {
    const blobId = typeof meta.transcript_blob === "string" ? meta.transcript_blob : "";
    const ext =
        typeof meta.transcript_blob_ext === "string" && meta.transcript_blob_ext
            ? meta.transcript_blob_ext
            : TRANSCRIPT_BLOB_EXT;
    if (!blobId) return null;
    const bytes = readBlob(tenant, product, blobId, ext);
    if (!bytes) return null;
    try {
        const parsed = JSON.parse(bytes.toString("utf8")) as TranscriptIR;
        if (!parsed || !Array.isArray(parsed.segments)) return null;
        if (!parsed.speaker_overrides || typeof parsed.speaker_overrides !== "object") {
            parsed.speaker_overrides = {};
        }
        return parsed;
    } catch {
        return null;
    }
}

/** Dual-read: blob full segments preferred; legacy inline meta.segments fallback. */
export function segmentsFromTranscriptMeta(
    tenant: string,
    product: Product,
    meta: Record<string, unknown>,
): TranscriptSegment[] | null {
    const ir = loadTranscriptIR(tenant, product, meta);
    if (ir && ir.segments.length > 0) {
        return ir.segments.map((s) => ({
            start: s.start,
            end: s.end,
            speaker: s.speaker,
            text: s.text,
        }));
    }
    if (Array.isArray(meta.segments) && meta.segments.length > 0) {
        return meta.segments as TranscriptSegment[];
    }
    return null;
}

/** Write operator names onto TranscriptIR. Does not rewrite ASR `segments[].speaker`. */
export function applySpeakerOverridesToIR(
    ir: TranscriptIR,
    overrides: SpeakerOverrideMap,
): TranscriptIR {
    const speaker_overrides: SpeakerOverrideMap = {};
    for (const sp of ir.speakers) {
        const name = overrides[sp]?.display_name?.trim() || null;
        speaker_overrides[sp] = { display_name: name };
    }
    return { ...ir, speaker_overrides };
}

/**
 * Persist a speaker-name PATCH onto the transcript blob. Returns null when there
 * is no TranscriptIR (legacy inline meta cannot hold durable overrides).
 */
export function persistSpeakerOverrides(
    tenant: string,
    product: Product,
    meta: Record<string, unknown>,
    patch: unknown,
): { ir: TranscriptIR; meta: TranscriptMeta } | null {
    const ir = loadTranscriptIR(tenant, product, meta);
    const blobId = typeof meta.transcript_blob === "string" ? meta.transcript_blob : "";
    if (!ir || !blobId) return null;
    const merged = mergeSpeakerOverrides(ir.speakers, ir.speaker_overrides, patch);
    const next = applySpeakerOverridesToIR(ir, merged);
    return { ir: next, meta: persistTranscriptBlob(tenant, product, blobId, next) };
}

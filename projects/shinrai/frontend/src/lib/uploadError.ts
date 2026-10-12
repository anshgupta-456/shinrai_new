/**
 * What a failed upload says. The upload helpers reject with `ingest <status>: <first 160 chars of the body>`; shown raw, a file
 * over the size limit read as `ingest 413: {"error":"payload_too_large",...}`. A too-large file gets a sentence that names the
 * limit; every other failure keeps its message exactly as before.
 */
function megabytes(bytes: number): string {
    const mb = bytes / (1024 * 1024);
    return Number.isInteger(mb) ? `${mb}` : `${Math.round(mb * 10) / 10}`;
}

/** The limit in bytes a 413 body states: the Core BE's `limit_bytes`, or the parser's "…the 20MB upload cap" wording. */
function statedLimitBytes(body: string): number | null {
    const bytes = /"limit_bytes"\s*:\s*(\d+)/.exec(body);
    if (bytes) return Number(bytes[1]);
    const mb = /(\d+(?:\.\d+)?)\s*MB\s+upload\s+cap/i.exec(body);
    return mb ? Number(mb[1]) * 1024 * 1024 : null;
}

export function uploadErrorMessage(err: unknown, ja: boolean, fallback: string): string {
    if (!(err instanceof Error)) return fallback;
    const m = /^ingest 413\b:?([\s\S]*)$/.exec(err.message);
    if (!m) return err.message;
    const limit = statedLimitBytes(m[1]);
    if (limit === null) return ja ? "ファイルがアップロード上限を超えています。" : "This file is larger than the upload limit.";
    const mb = megabytes(limit);
    return ja ? `ファイルがアップロード上限（${mb} MB）を超えています。` : `This file is larger than the ${mb} MB upload limit.`;
}

/**
 * How large a document upload may be.
 *
 * One setting, `SHINRAI_INGEST_MAX_UPLOAD_MB`, read by this process and by the ingest sidecar (`guards.max_upload_bytes`), so the
 * two layers accept the same sizes. It was a fixed 25 MB here and 20 MB there: a 22 MB, 78-page lecture deck passed this layer
 * and was refused by the sidecar, and nothing in it was read. The default is 100 MB; page, pixel and decompression budgets in
 * the sidecar still bound what a large file can cost.
 *
 * Read when used, never at import: `BE/.env` is loaded before the server starts but not necessarily before a module is.
 */
export const DEFAULT_MAX_UPLOAD_BYTES = 100 * 1024 * 1024;

export function maxUploadBytes(): number {
    const raw = (process.env.SHINRAI_INGEST_MAX_UPLOAD_MB ?? "").trim();
    const mb = raw === "" ? NaN : Number(raw);
    if (!Number.isFinite(mb) || mb <= 0) return DEFAULT_MAX_UPLOAD_BYTES;
    return Math.floor(mb * 1024 * 1024);
}

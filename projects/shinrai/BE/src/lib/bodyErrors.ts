/**
 * The client errors the body parser raises, answered as client errors.
 *
 * The global error handler used to turn every error into `500 internal_error`. A file over the upload limit is the user's
 * request being too large, not the server failing: it must say so, and say what the limit is, or the browser shows an
 * unexplained failed upload. Only body-parser's own errors qualify (known `type` AND the status it sets); anything else is
 * still a 500, and the response carries a fixed code and sentence, never the error's own message.
 */
type ClientError = { status: number; body: Record<string, unknown> };

const BAD_REQUEST = new Set(["entity.parse.failed", "entity.verify.failed", "request.aborted", "request.size.invalid", "stream.encoding.set"]);
const UNSUPPORTED = new Set(["encoding.unsupported", "charset.unsupported"]);

function megabytes(bytes: number): string {
    const mb = bytes / (1024 * 1024);
    return Number.isInteger(mb) ? `${mb}` : `${Math.round(mb * 10) / 10}`;
}

export function clientErrorOf(err: unknown): ClientError | null {
    if (typeof err !== "object" || err === null) return null;
    const e = err as { type?: unknown; status?: unknown; limit?: unknown };
    if (typeof e.type !== "string" || typeof e.status !== "number") return null;
    if (e.type === "entity.too.large" && e.status === 413) {
        const limit = typeof e.limit === "number" && e.limit > 0 ? e.limit : null;
        return {
            status: 413,
            body: {
                error: "payload_too_large",
                ...(limit !== null ? { limit_bytes: limit } : {}),
                message: limit !== null ? `the file exceeds the ${megabytes(limit)} MB upload limit` : "the file exceeds the upload limit",
            },
        };
    }
    if (BAD_REQUEST.has(e.type) && e.status === 400) {
        return { status: 400, body: { error: "bad_request", message: "the request body could not be read" } };
    }
    if (UNSUPPORTED.has(e.type) && e.status === 415) {
        return { status: 415, body: { error: "unsupported_media_type", message: "the request encoding is not supported" } };
    }
    return null;
}

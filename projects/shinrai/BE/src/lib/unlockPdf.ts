/**
 * unlockPdf.ts — ask the document parser for an UNLOCKED COPY of a password-protected PDF.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Statements from banks and depositories are locked with the account holder's PAN or date of birth. With the password the
 * owner types, the parser sidecar (POST /unlock) returns the PDF without the lock; the caller runs it through the normal
 * reading job IN MEMORY. Nothing here stores or logs the password, and the stored original stays encrypted on disk.
 */

export type UnlockOutcome =
    | { ok: true; bytes: Buffer; wasLocked: boolean }
    | { ok: false; reason: "wrong_password" | "unavailable" | "rejected" };

export async function unlockPdfViaSidecar(opts: {
    sidecarUrl: string;
    tenant: string;
    product: string;
    filename: string;
    bytes: Buffer;
    password: string;
    timeoutMs?: number;
    fetchImpl?: typeof fetch;
}): Promise<UnlockOutcome> {
    const doFetch = opts.fetchImpl ?? fetch;
    const form = new FormData();
    form.set("tenant_id", opts.tenant);
    form.set("product", opts.product);
    form.set("password", opts.password);
    form.set("file", new Blob([new Uint8Array(opts.bytes)], { type: "application/pdf" }), opts.filename);
    let res: Response;
    try {
        res = await doFetch(`${opts.sidecarUrl.replace(/\/+$/, "")}/unlock`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(opts.timeoutMs ?? 60_000),
        });
    } catch {
        return { ok: false, reason: "unavailable" };
    }
    if (res.status === 502 || res.status === 503 || res.status === 504) return { ok: false, reason: "unavailable" };
    if (res.status === 422) {
        // The sidecar's own words ("the password is incorrect for this PDF"); anything else 422 is a different refusal.
        const said = await res
            .json()
            .then((b: { error?: { en?: unknown } }) => (typeof b?.error?.en === "string" ? b.error.en : ""))
            .catch(() => "");
        return { ok: false, reason: /password is incorrect/i.test(said) ? "wrong_password" : "rejected" };
    }
    if (!res.ok) return { ok: false, reason: "rejected" };
    const bytes = Buffer.from(await res.arrayBuffer());
    if (bytes.length === 0) return { ok: false, reason: "rejected" };
    return { ok: true, bytes, wasLocked: res.headers.get("x-was-locked") === "1" };
}

/** A password is a short string; refuse anything else before it goes anywhere. */
export function validPassword(raw: unknown): raw is string {
    return typeof raw === "string" && raw.length >= 1 && raw.length <= 256;
}

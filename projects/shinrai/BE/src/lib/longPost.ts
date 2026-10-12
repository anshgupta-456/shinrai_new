/**
 * longPost.ts — POST a form to a service that answers only when it has finished, however long that takes.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * NOT global fetch. The transcriber (a whole recording) and the document parser (a whole document, OCR page by page) answer
 * only when the job is done — minutes on CPU or when a scan is long — and undici (fetch) abandons a request whose response
 * headers have not arrived after 300 s (HeadersTimeoutError, "fetch failed") whatever AbortSignal.timeout says. Transcription
 * hit that on every real meeting (live, 2026-10-10); a long OCR'd document hits it the same way, and was then reported as
 * "the document parser could not be reached" and retried into the ground. node:http has no such limit, so the request is sent
 * with it and the caller's own budget is the only deadline.
 */
import http from "node:http";
import https from "node:https";

/**
 * One POST of a form with no response-header timeout; resolves to a Response, rejects at `timeoutMs` overall.
 * `label` names the job in the timeout message ("transcription timed out after 600s").
 */
export async function postLongForm(url: string, form: FormData, timeoutMs: number, label = "request"): Promise<Response> {
    // Let the platform serialise the multipart body and pick the boundary, then send those exact bytes.
    const encoded = new Request(url, { method: "POST", body: form });
    const contentType = encoded.headers.get("content-type") ?? "";
    const body = Buffer.from(await encoded.arrayBuffer());
    const target = new URL(url);
    const transport = target.protocol === "https:" ? https : http;
    return await new Promise<Response>((resolve, reject) => {
        const timer = setTimeout(() => req.destroy(new Error(`${label} timed out after ${Math.round(timeoutMs / 1000)}s`)), timeoutMs);
        const req = transport.request(
            target,
            { method: "POST", headers: { "content-type": contentType, "content-length": String(body.length) } },
            (res) => {
                const chunks: Buffer[] = [];
                res.on("data", (c: Buffer) => chunks.push(c));
                res.on("error", (e) => {
                    clearTimeout(timer);
                    reject(e);
                });
                res.on("end", () => {
                    clearTimeout(timer);
                    const headers = new Headers();
                    for (const [k, v] of Object.entries(res.headers)) {
                        if (typeof v === "string") headers.set(k, v);
                        else if (Array.isArray(v)) for (const item of v) headers.append(k, item);
                    }
                    resolve(new Response(Buffer.concat(chunks), { status: res.statusCode ?? 502, headers }));
                });
            },
        );
        req.on("error", (e) => {
            clearTimeout(timer);
            reject(e);
        });
        req.end(body);
    });
}

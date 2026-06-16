/**
 * Gmail MIME parsing — charset suffixes on text/html must not break rich bodies.
 */
import assert from "node:assert/strict";
import { test } from "node:test";

// Mirror the production mimeBase + decodeHtml logic (kept in sync with gmail.ts).
function mimeBase(mime?: string): string {
    return (mime || "").split(";")[0].trim().toLowerCase();
}

function decodeHtml(part: {
    mimeType?: string;
    body?: { data?: string };
    parts?: unknown[];
}): string {
    const mt = mimeBase(part.mimeType);
    if (mt === "text/html" && part.body?.data) {
        return Buffer.from(part.body.data, "base64url").toString("utf8");
    }
    if (part.parts) {
        for (const p of part.parts as typeof part[]) {
            if (mimeBase(p.mimeType) === "text/html") {
                const h = decodeHtml(p);
                if (h) return h;
            }
        }
    }
    return "";
}

test("decodeHtml accepts text/html with charset parameter", () => {
    const html = "<html><body><p>Bose sale</p></body></html>";
    const data = Buffer.from(html).toString("base64url");
    const got = decodeHtml({
        mimeType: "text/html; charset=UTF-8",
        body: { data },
    });
    assert.equal(got, html);
});

test("decodeHtml finds nested html part under multipart", () => {
    const html = "<table><tr><td>Promo</td></tr></table>";
    const data = Buffer.from(html).toString("base64url");
    const got = decodeHtml({
        mimeType: "multipart/alternative",
        parts: [
            { mimeType: "text/plain; charset=UTF-8", body: { data: Buffer.from("plain").toString("base64url") } },
            { mimeType: "text/html; charset=\"UTF-8\"", body: { data } },
        ],
    });
    assert.equal(got, html);
});

/**
 * emailSanitizerQuotes.test.mts — a `>` inside a quoted attribute value, or a handler glued to the end of a quoted value, must not
 * hide a handler or a script URL from the email sanitizer (2026-11-03 audit: `<img alt="a>b" onerror=…>` came through verbatim
 * because the tag pattern stopped at the first `>`; the reader frame's sandbox was the only thing left stopping it).
 * These run without a DOMParser, so they pin the text passes; the browser adds a DOM pass on top.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { sanitizeEmailHtml } from "../../src/components/email/emailUtils.ts";

const HOSTILE = [
    `<img alt="a>b" src=x onerror=steal()>`,
    `<img alt='1>2>3' src=q onerror="steal()">`,
    `<a title="a>b" href="javascript:steal()">pay</a>`,
    `<div data-x="y>z" onclick="steal()">x</div>`,
    `<svg><use data-t="a>b" xlink:href="data:image/svg+xml,zz"/></svg>`,
    `<img src="x"onerror="steal()">`,
    `<a href='#'onmouseover=steal()>x</a>`,
    `<iframe title="a>b" src="https://evil.example"></iframe>`,
    `<meta content="0;a>b" http-equiv="refresh" url="https://phish.example">`,
];

for (const payload of HOSTILE) {
    test(`neutralised: ${payload}`, () => {
        const out = sanitizeEmailHtml(payload).toLowerCase();
        assert.doesNotMatch(out, /[\s/"']on[a-z]+\s*=/, `a handler survived: ${out}`);
        assert.doesNotMatch(out, /javascript:|data:image\/svg/, `a script URL survived: ${out}`);
        assert.doesNotMatch(out, /<\s*(iframe|meta)\b/, `a frame or meta survived: ${out}`);
    });
}

test("ordinary mail with a > in an attribute is left as it was", () => {
    const html = `<p title="2 > 1">Price <b>¥1,200</b> — see <a href="https://example.com/q?a=1&b=2">details</a></p><img alt="logo" src="https://cdn.example.com/l.png">`;
    assert.equal(sanitizeEmailHtml(html), html);
});

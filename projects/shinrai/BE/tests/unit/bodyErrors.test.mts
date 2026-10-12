// A request the body parser refuses is the client's problem and must be answered as one.
//
// The global error handler turned every error into `500 internal_error`, including body-parser's own: a file over the upload
// limit came back as an opaque server error (the browser reported a failed upload with nothing to act on), a malformed JSON
// body the same. Only body-parser's own client errors are classified here; everything else stays a 500, and the response is a
// fixed code, never the error's message.
//
// Run: node --experimental-strip-types --test tests/unit/bodyErrors.test.mts

import assert from "node:assert/strict";
import test from "node:test";

import { clientErrorOf } from "../../src/lib/bodyErrors.ts";

function bodyParserError(type: string, status: number, extra: Record<string, unknown> = {}): Error {
    return Object.assign(new Error(`body-parser: ${type}`), { type, status, statusCode: status, expose: true, ...extra });
}

test("an upload over the limit is a 413 that names the limit in whole megabytes", () => {
    const out = clientErrorOf(bodyParserError("entity.too.large", 413, { limit: 25 * 1024 * 1024, length: 26_000_000 }));
    assert.equal(out?.status, 413);
    assert.equal(out?.body.error, "payload_too_large");
    assert.equal(out?.body.limit_bytes, 25 * 1024 * 1024);
    assert.match(String(out?.body.message), /25 ?MB/);
});

test("a limit that is not a whole number of megabytes is still stated plainly", () => {
    const out = clientErrorOf(bodyParserError("entity.too.large", 413, { limit: 512 * 1024 }));
    assert.equal(out?.status, 413);
    assert.match(String(out?.body.message), /0\.5 ?MB/);
});

test("a malformed body is a 400, and the parser's message is not echoed", () => {
    const out = clientErrorOf(bodyParserError("entity.parse.failed", 400));
    assert.deepEqual(out, { status: 400, body: { error: "bad_request", message: "the request body could not be read" } });
});

test("an aborted request and an unsupported encoding are client errors too", () => {
    assert.equal(clientErrorOf(bodyParserError("request.aborted", 400))?.status, 400);
    assert.equal(clientErrorOf(bodyParserError("encoding.unsupported", 415))?.status, 415);
    assert.equal(clientErrorOf(bodyParserError("charset.unsupported", 415))?.status, 415);
});

test("anything else stays a server error: plain errors, unknown types, non-errors", () => {
    assert.equal(clientErrorOf(new Error("boom")), null);
    assert.equal(clientErrorOf(Object.assign(new Error("db"), { status: 500 })), null);
    assert.equal(clientErrorOf(bodyParserError("something.else", 413)), null);
    assert.equal(clientErrorOf("entity.too.large"), null);
    assert.equal(clientErrorOf(null), null);
    assert.equal(clientErrorOf(undefined), null);
});

test("an error that merely claims a type, without the parser's status, is not trusted", () => {
    assert.equal(clientErrorOf(Object.assign(new Error("x"), { type: "entity.too.large" })), null);
    assert.equal(clientErrorOf(Object.assign(new Error("x"), { type: "entity.too.large", status: 500 })), null);
});

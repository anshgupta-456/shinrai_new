// The size a document upload may be, shared by the Core BE and the ingest sidecar.
//
// It was a fixed 25 MB here and 20 MB in the sidecar: a 22 MB, 78-page lecture deck got past the BE and was refused by the
// sidecar ("ingest 413"), and nothing in it was read. Both layers now read SHINRAI_INGEST_MAX_UPLOAD_MB (default 100) when they
// need it, so they cannot drift apart again.
//
// Run: node --experimental-strip-types --test tests/unit/uploadLimit.test.mts

import assert from "node:assert/strict";
import test from "node:test";

import { DEFAULT_MAX_UPLOAD_BYTES, maxUploadBytes } from "../../src/lib/uploadLimit.ts";

const KEY = "SHINRAI_INGEST_MAX_UPLOAD_MB";

function withSetting<T>(value: string | undefined, fn: () => T): T {
    const before = process.env[KEY];
    if (value === undefined) delete process.env[KEY];
    else process.env[KEY] = value;
    try {
        return fn();
    } finally {
        if (before === undefined) delete process.env[KEY];
        else process.env[KEY] = before;
    }
}

test("the default is 100 MB, enough for a 22 MB lecture deck", () => {
    assert.equal(DEFAULT_MAX_UPLOAD_BYTES, 100 * 1024 * 1024);
    assert.equal(withSetting(undefined, maxUploadBytes), 100 * 1024 * 1024);
    assert.ok(22 * 1024 * 1024 <= withSetting(undefined, maxUploadBytes));
});

test("a positive setting is honoured, fractions included", () => {
    assert.equal(withSetting("250", maxUploadBytes), 250 * 1024 * 1024);
    assert.equal(withSetting("0.5", maxUploadBytes), 512 * 1024);
});

test("a nonsense setting keeps the default instead of disabling the cap or refusing everything", () => {
    for (const junk of ["", "abc", "0", "-5", "NaN", "Infinity", " "]) {
        assert.equal(withSetting(junk, maxUploadBytes), DEFAULT_MAX_UPLOAD_BYTES, `setting ${JSON.stringify(junk)}`);
    }
});

test("the setting is read when used, not when the module loads", () => {
    assert.equal(withSetting("2", maxUploadBytes), 2 * 1024 * 1024);
    assert.equal(withSetting("3", maxUploadBytes), 3 * 1024 * 1024);
});

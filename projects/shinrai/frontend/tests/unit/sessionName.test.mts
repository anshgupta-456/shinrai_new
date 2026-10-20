import assert from "node:assert/strict";
import test from "node:test";

import { nameFromToken } from "../../src/lib/sessionName.ts";

const token = (claims: Record<string, unknown>) => {
    const b64 = (o: unknown) => Buffer.from(JSON.stringify(o)).toString("base64url");
    return `${b64({ alg: "HS256" })}.${b64(claims)}.sig`;
};

test("the display name claim wins, reduced to the first word", () => {
    assert.equal(nameFromToken(token({ name: "Ansh Gupta", email: "operator@shinrai.local" })), "Ansh");
    assert.equal(nameFromToken(token({ name: "  Priya  ", email: "x@y.example" })), "Priya");
    assert.equal(nameFromToken(token({ name: "田中 太郎" })), "田中");
});

test("without a name, the first part of the email's local part", () => {
    assert.equal(nameFromToken(token({ email: "ansh.gupta@acme.example" })), "Ansh");
    assert.equal(nameFromToken(token({ email: "operator@shinrai.local" })), "Operator");
    assert.equal(nameFromToken(token({ email: "priya_s@acme.example" })), "Priya");
});

test("an unusable token gives no name, never a throw", () => {
    assert.equal(nameFromToken("not-a-token"), "");
    assert.equal(nameFromToken(""), "");
    assert.equal(nameFromToken(token({})), "");
    assert.equal(nameFromToken(`a.${"!!!"}.c`), "");
    assert.equal(nameFromToken(token({ name: 42, email: 7 })), "");
});

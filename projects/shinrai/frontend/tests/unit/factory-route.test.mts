import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

const routeSource = readFileSync(
    join(process.cwd(), "src", "app", "factory", "[[...path]]", "page.tsx"),
    "utf8",
);

test("bookmarked unauthenticated Factory routes return to the protected launcher", () => {
    assert.match(routeSource, /redirect\("\/login\?next=\/factory"\)/u);
});

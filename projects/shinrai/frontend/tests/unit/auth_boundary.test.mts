import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const frontendRoot = fileURLToPath(new URL("../..", import.meta.url));

function sourceFiles(path: string): string[] {
    return readdirSync(path, { withFileTypes: true }).flatMap((entry) => {
        const child = `${path}/${entry.name}`;
        if (entry.isDirectory()) return sourceFiles(child);
        return /\.(?:ts|tsx|js|mjs)$/.test(entry.name) ? [child] : [];
    });
}

test("frontend has no dev-login route or JWT signing source", () => {
    assert.equal(existsSync(`${frontendRoot}/src/app/api/dev-login/route.ts`), false);
    assert.equal(existsSync(`${frontendRoot}/src/lib/devAuth.ts`), false);

    for (const path of sourceFiles(`${frontendRoot}/src`)) {
        const source = readFileSync(path, "utf8");
        assert.doesNotMatch(source, /SUPABASE_JWT_SECRET|jsonwebtoken|\bjwt\.sign\b/);
    }
});

test("EN/JA login page remains login-only with no signup or static credential", () => {
    const source = readFileSync(`${frontendRoot}/src/app/login/page.tsx`, "utf8");
    assert.match(source, /\(\["en", "ja"\] as const\)/);
    assert.match(source, /authEmail/);
    assert.match(source, /authPassword/);
    assert.match(source, /messages\.signIn/);
    assert.doesNotMatch(source, /\/auth\/signup|create account|password123|user@shinrai\.shristyverse\.com/i);
});

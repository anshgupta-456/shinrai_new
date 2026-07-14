import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const frontendRoot = fileURLToPath(new URL("../..", import.meta.url));
const sourceRoots = [path.join(frontendRoot, "src"), path.join(frontendRoot, "../BE/src")];
const sourceExtensions = new Set([".css", ".js", ".mjs", ".ts", ".tsx"]);

function sourceFiles(root: string): string[] {
    return readdirSync(root, { withFileTypes: true }).flatMap((entry) => {
        const target = path.join(root, entry.name);
        if (entry.isDirectory()) return sourceFiles(target);
        return sourceExtensions.has(path.extname(entry.name)) ? [target] : [];
    });
}

const FACTORY_SESSION_BRIDGE_FILES = new Set([
    "src/app/api/factory/session/route.ts",
    "src/app/factory/page.tsx",
    "src/app/login/page.tsx",
    "../BE/src/routes/auth.ts",
]);

test("shared Core source permits only the Factory session bridge, never Factory product ownership", () => {
    const violations = sourceRoots.flatMap((root) =>
        sourceFiles(root).flatMap((file) => {
            const contents = readFileSync(file, "utf8");
            return /\bfactory\b|factory_|\/agent\/factory|sketchCopilot/iu.test(contents)
                ? [path.relative(frontendRoot, file)]
                : [];
        }),
    );
    assert.deepEqual([...new Set(violations)].sort(), [...FACTORY_SESSION_BRIDGE_FILES].sort());
});

test("Factory bridge keeps the validated session HttpOnly, secure in production, and path-scoped", () => {
    const route = readFileSync(
        path.join(frontendRoot, "src/app/api/factory/session/route.ts"),
        "utf8",
    );
    assert.match(route, /auth\/factory\/session/u);
    assert.match(route, /httpOnly:\s*true/u);
    assert.match(route, /secure:\s*process\.env\.NODE_ENV === "production"/u);
    assert.match(route, /path:\s*"\/factory"/u);
    assert.doesNotMatch(route, /NEXT_PUBLIC|localStorage|sessionStorage/u);
});

test("retired Factory helper modules cannot return to shared Core", () => {
    const relativeFiles = sourceRoots.flatMap((root) =>
        sourceFiles(root).map((file) => path.relative(frontendRoot, file)),
    );
    const retired = [
        "src/lib/sketchCopilot.ts",
        "../BE/src/lib/drawingAttachments.ts",
        "../BE/src/lib/drawingEmailHook.ts",
    ];
    for (const file of retired) assert.equal(relativeFiles.includes(file), false, file);
});

test("the legacy path is an external redirect, not a Core product route", () => {
    const config = readFileSync(path.join(frontendRoot, "next.config.ts"), "utf8");
    assert.match(
        config,
        /const factoryApp = process\.env\.FACTORY_APP_URL \?\? ["']https:\/\/factory\.shristyverse\.com["']/u,
    );
    assert.match(config, /source:\s*["']\/factory\/:path\*["']/u);
    assert.match(config, /source:\s*["']\/factory\/:path\*["'],\s*destination:\s*factoryApp/u);
});

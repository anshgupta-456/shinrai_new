/**
 * One assistant dock per page: a page that mounts its own dock hides the shell's.
 *
 * Found live 2026-11-25: Calendar, Meetings, Files and a project page each mount their own AssistantDock (with the
 * selected event, the open document or the project id), and the shell layout mounted a second one on top of it — same
 * place, same z-index, later in the page, so it was the one people typed into. Questions asked on a project page went
 * out as ordinary chats (no project scope), page context never arrived, and an ask sent to "calendar" ran twice.
 *
 * Run: node --experimental-strip-types --test tests/unit/pageDock.test.mts
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { pageDockCount, registerPageDock, shellDockShown, subscribePageDocks } from "../../src/lib/dockLauncher.ts";

test("the shell dock shows on a dock page only while no page dock is mounted", () => {
    assert.equal(shellDockShown("/corporate/email", 0), true);
    assert.equal(shellDockShown("/corporate/calendar", 1), false);
    assert.equal(shellDockShown("/corporate/projects/prj_d0c9d4ae34ba10e4", 2), false);
    // never on the Assistant page, Home, Approvals or Settings, docks or not
    for (const p of ["/corporate/assistant", "/corporate/home", "/corporate/approvals", "/corporate/settings", "/corporate"]) {
        assert.equal(shellDockShown(p, 0), false, p);
    }
});

test("a page dock is counted while mounted, and releasing it twice counts once", () => {
    const before = pageDockCount();
    const a = registerPageDock();
    const b = registerPageDock();
    assert.equal(pageDockCount(), before + 2);
    a();
    a(); // React may run a cleanup more than once; the count must not go below what is mounted
    assert.equal(pageDockCount(), before + 1);
    b();
    assert.equal(pageDockCount(), before);
});

test("the shell dock is told when a page dock comes and goes", () => {
    let calls = 0;
    const stop = subscribePageDocks(() => {
        calls += 1;
    });
    const release = registerPageDock();
    release();
    assert.equal(calls, 2);
    stop();
    registerPageDock()();
    assert.equal(calls, 2, "no calls after unsubscribing");
});

test("wiring: every page dock registers itself, and the shell dock hides behind one", () => {
    const dock = readFileSync(new URL("../../src/components/dock/AssistantDock.tsx", import.meta.url), "utf8");
    const shell = readFileSync(new URL("../../src/components/dock/ShellAssistantDock.tsx", import.meta.url), "utf8");
    assert.match(dock, /useEffect\(\(\) => \(shell \? undefined : registerPageDock\(\)\), \[shell\]\);/);
    assert.match(shell, /useSyncExternalStore\(subscribePageDocks, pageDockCount, \(\) => 0\)/);
    assert.match(shell, /if \(!shellDockShown\(pathname, pageDocks\)\) \{\s*return null;/);
    assert.match(shell, /<AssistantDock shell /);
});

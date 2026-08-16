/**
 * local-first-meetings.smoke.mjs — ASR/minutes → meetings catalog SoR.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
} from "../src/lib/localFirst/index.ts";
import { touchMeetingCatalog } from "../src/lib/meetingCatalog.ts";
import { executeMeetingMinutesWriteback } from "../src/lib/recordExecutors.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-meetings-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
    DB: process.env.SHINRAI_DB_PATH,
};
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SHINRAI_DB_PATH = path.join(tmpRoot, "core.db");
resetLocalChatStoreCacheForTests();

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("local-first-meetings.smoke");

check("touch_recording_then_transcript", () => {
    const row1 = touchMeetingCatalog({
        tenant: "tenant-mtg",
        product: "corporate",
        meetingId: "mtg_1",
        title: "Standup",
        status: "recording",
    });
    assert.ok(row1);
    assert.equal(row1.status, "recording");
    assert.equal(row1.has_transcript, 0);

    const row2 = touchMeetingCatalog({
        tenant: "tenant-mtg",
        product: "corporate",
        meetingId: "mtg_1",
        status: "transcribed",
        has_transcript: true,
    });
    assert.ok(row2);
    assert.equal(row2.title, "Standup");
    assert.equal(row2.status, "transcribed");
    assert.equal(row2.has_transcript, 1);

    const listed = openLocalChatStore("tenant-mtg", "corporate").listMeetings();
    assert.equal(listed.length, 1);
    assert.equal(listed[0].meeting_id, "mtg_1");
});

check("minutes_writeback_sets_has_minutes", () => {
    executeMeetingMinutesWriteback({
        tenant_id: "tenant-mtg",
        product: "corporate",
        body: JSON.stringify({
            meeting_id: "mtg_1",
            title: "Standup",
            minutes_md: "# Minutes\n- ship it",
        }),
    });
    const row = openLocalChatStore("tenant-mtg", "corporate").getMeeting("mtg_1");
    assert.ok(row);
    assert.equal(row.has_minutes, 1);
    assert.equal(row.status, "minutes_ready");
    assert.equal(row.has_transcript, 1);
});

check("fail_soft_when_local_first_off", () => {
    process.env.SHINRAI_LOCAL_FIRST = "0";
    const row = touchMeetingCatalog({
        tenant: "tenant-mtg",
        product: "corporate",
        meetingId: "mtg_off",
        status: "recording",
    });
    assert.equal(row, null);
    process.env.SHINRAI_LOCAL_FIRST = "1";
});

check("edu_corp_separation", () => {
    touchMeetingCatalog({
        tenant: "tenant-mtg",
        product: "education",
        meetingId: "mtg_edu",
        title: "Lecture",
        status: "transcribed",
        has_transcript: true,
    });
    assert.equal(
        openLocalChatStore("tenant-mtg", "corporate").listMeetings().filter((m) => m.meeting_id === "mtg_edu")
            .length,
        0,
    );
    assert.equal(openLocalChatStore("tenant-mtg", "education").getMeeting("mtg_edu")?.title, "Lecture");
});

if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;
if (prev.DB === undefined) delete process.env.SHINRAI_DB_PATH;
else process.env.SHINRAI_DB_PATH = prev.DB;
resetLocalChatStoreCacheForTests();
try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failures) {
    console.error(`FAILED ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");

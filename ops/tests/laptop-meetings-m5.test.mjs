/**
 * Shape gate for M5 meetings prove script.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const prove = readFileSync(join(root, "ops", "laptop-meetings-m5-prove.ts"), "utf8");
const meetings = readFileSync(
  join(root, "projects", "shinrai", "BE", "src", "routes", "meetings.ts"),
  "utf8",
);
const catalog = readFileSync(
  join(root, "projects", "shinrai", "BE", "src", "lib", "meetingCatalog.ts"),
  "utf8",
);
const omni = readFileSync(
  join(root, "projects", "shinrai", "BE", "src", "routes", "omnisearch.ts"),
  "utf8",
);
const tx = readFileSync(
  join(root, "projects", "shinrai", "BE", "src", "lib", "meetingTranscript.ts"),
  "utf8",
);

assert.match(prove, /LAPTOP_MEETINGS_M5_PROVE_OK/);
assert.match(prove, /asr-url-not-spark/);
assert.match(meetings, /source_kind:\s*"meeting_transcript"/);
assert.match(meetings, /persistTranscriptBlob/);
assert.match(meetings, /\/meetings\/:meeting_id\/transcript/);
assert.match(catalog, /searchMeetingsFacet/);
assert.match(omni, /meetings,/);
assert.match(tx, /shinrai\.transcript_ir\/v1/);
assert.doesNotMatch(meetings, /MAX_META_SEGMENTS\s*=\s*800/);

console.log("OK laptop-meetings-m5.test 8/8");

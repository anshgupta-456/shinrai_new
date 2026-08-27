/**
 * roster-name-propose.smoke.mjs — photographed name block → roster propose (D-001).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Core reads the submission the same way grading evidence does, extracts a
 * labeled 氏名, and proposes roster matches. It must not bind. Corporate is 404.
 */
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { createServer } from "node:http";
import jwt from "jsonwebtoken";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-nameprop-"));
const TENANT = "tenant-nameprop";
const FILE_ID = "sub_named";
const SHEET = "氏名：山田太郎\nQ1. 光合成とは何か。\n解答: 光を使って養分を作る過程";
const JWT_SECRET = "a".repeat(48);

process.env.SHINRAI_DB_PATH = join(dir, "nameprop.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
delete process.env.SHINRAI_LOCAL_FIRST;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/document/text") {
        let raw = "";
        req.on("data", (c) => {
            raw += c;
        });
        req.on("end", () => {
            const body = JSON.parse(raw || "{}");
            const own =
                body.tenant_id === TENANT &&
                body.product === "education" &&
                body.document_id === FILE_ID;
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ text: own ? SHEET : "" }));
        });
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");

const edu = getDb().open(TENANT, "education");
edu.importRosterCsv("氏名,クラス\n山田太郎,3-A\n佐藤花子,3-A\n");
edu.insertFile({
    file_id: FILE_ID,
    name: "sheet.jpg",
    kind: "submission",
    folder: "/",
    size_bytes: 12,
    meta: JSON.stringify({ blob_ext: ".jpg" }),
});
const g = edu.insertGrade({ submission_id: FILE_ID, score: "0", items: [] });

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

function token(product) {
    return jwt.sign(
        { sub: TENANT, scope: `shinrai:ops:${product}` },
        JWT_SECRET,
        { algorithm: "HS256", expiresIn: "1h" },
    );
}

function H(product, extra = {}) {
    return {
        Authorization: `Bearer ${token(product)}`,
        "x-shinrai-product": product,
        ...extra,
    };
}

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

await check("missing file_id is 400", async () => {
    const r = await fetch(`${BE}/agent/roster/propose-from-file`, { headers: H("education") });
    assert.equal(r.status, 400);
});

await check("unknown file is 404, not an empty propose", async () => {
    const r = await fetch(`${BE}/agent/roster/propose-from-file?file_id=nope`, {
        headers: H("education"),
    });
    assert.equal(r.status, 404);
});

await check("corporate cannot propose from an education sheet", async () => {
    const r = await fetch(`${BE}/agent/roster/propose-from-file?file_id=${FILE_ID}`, {
        headers: H("corporate"),
    });
    assert.equal(r.status, 404);
});

await check("labeled 氏名 proposes the roster match and does not bind", async () => {
    const r = await fetch(`${BE}/agent/roster/propose-from-file?file_id=${FILE_ID}`, {
        headers: H("education"),
    });
    assert.equal(r.status, 200);
    const body = await r.json();
    assert.equal(body.name_hint, "山田太郎");
    assert.equal(body.students[0]?.roster_name, "山田太郎");
    assert.equal(edu.getGrade(g.grade_id)?.student_id, "");
});

server.close();
fakeBrain.close();
if (failures > 0) process.exit(1);
console.log("roster-name-propose.smoke: 4/4");

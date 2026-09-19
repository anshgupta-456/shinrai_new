/**
 * seed-qa-workspace.mjs — fill the operator's Education + Factory tenants so a
 * local login can exercise every SKU without touching live Corporate mail.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Corporate stays on `tenant-corp-0001` (Gmail/Calendar already live there).
 * Education + Factory were membership-only empty namespaces; this seed is
 * idempotent and only writes when the cockpit-required rows are missing.
 *
 * Usage:
 *   SHINRAI_DB_PATH=./.dev-data/shinrai.db node src/seed/seed-qa-workspace.mjs
 */
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";

import { openDbAt } from "../db/shinraiDb.ts";
import { seedDemoCasesIfEmpty, listFactoryCases } from "../lib/factoryCases.ts";

export const CORP_TENANT = "tenant-corp-0001";
export const EDU_TENANT = "tenant-edu-0001";
export const FACTORY_TENANT = "tenant-factory-0001";

function factoryPathFor(coreDbPath) {
    return process.env.SHINRAI_FACTORY_DB_PATH?.trim() || join(dirname(coreDbPath), "factory", "shinrai.db");
}

function seedEducationIfNeeded(core) {
    const edu = core.open(EDU_TENANT, "education");
    const files = edu.listFiles();
    const hasSubmission = files.some((f) => f.kind === "submission");
    const hasExamSource = files.some((f) => f.kind === "exam_source");

    if (edu.listChats().length === 0) {
        edu.upsertChat({
            chat_id: "qa-edu-chat-1",
            title: "Grade midterm set 3 vs rubric",
            last_turn_preview: "Ready to score the uploaded submissions.",
        });
    }
    if (!hasSubmission) {
        edu.insertFile({
            file_id: "qa-edu-submission-1",
            name: "中間試験_答案_佐藤.pdf",
            kind: "submission",
            folder: "/submissions",
            size_bytes: 48_128,
        });
    }
    if (!hasExamSource) {
        edu.insertFile({
            file_id: "qa-edu-exam-source-1",
            name: "第4章_教材.pdf",
            kind: "exam_source",
            folder: "/exams",
            size_bytes: 91_200,
        });
    }
    if (!files.some((f) => f.file_id === "qa-edu-rubric-1")) {
        edu.insertFile({
            file_id: "qa-edu-rubric-1",
            name: "採点ルーブリック.pdf",
            kind: "pdf",
            folder: "/rubrics",
            size_bytes: 12_400,
        });
    }

    const after = edu.listFiles();
    return {
        tenant: EDU_TENANT,
        chats: edu.listChats().length,
        submissions: after.filter((f) => f.kind === "submission").length,
        exam_sources: after.filter((f) => f.kind === "exam_source").length,
        files: after.length,
    };
}

function seedFactoryIfNeeded(factoryDbPath) {
    mkdirSync(dirname(factoryDbPath), { recursive: true });
    process.env.SHINRAI_FACTORY_DB_PATH = factoryDbPath;
    const factory = openDbAt(factoryDbPath, "factory");
    const fac = factory.open(FACTORY_TENANT, "factory");
    if (fac.listChats().length === 0) {
        fac.upsertChat({
            chat_id: "qa-fac-chat-1",
            title: "Plate bracket RFQ — hole confirm",
            last_turn_preview: "Waiting on operator confirmation of hole positions.",
        });
    }
    if (fac.listFiles().length === 0) {
        fac.insertFile({
            file_id: "qa-fac-drawing-1",
            name: "bracket-ss400.pdf",
            kind: "pdf",
            folder: "/drawings",
            size_bytes: 220_416,
        });
    }
    seedDemoCasesIfEmpty(FACTORY_TENANT, "factory");
    const cases = listFactoryCases(FACTORY_TENANT, "factory", 50);
    const summary = {
        tenant: FACTORY_TENANT,
        chats: fac.listChats().length,
        files: fac.listFiles().length,
        cases: cases.length,
    };
    factory.close();
    return summary;
}

/** Seed Education + Factory QA fixtures into the DBs at these paths. */
export function seedQaWorkspace(coreDbPath, factoryDbPath = factoryPathFor(coreDbPath)) {
    const core = openDbAt(coreDbPath, "core");
    const education = seedEducationIfNeeded(core);
    core.close();
    const factory = seedFactoryIfNeeded(factoryDbPath);
    return {
        education,
        factory,
        corporate: { tenant: CORP_TENANT, note: "left intact — live mailbox/calendar live here" },
    };
}

if (import.meta.url === `file://${process.argv[1]}` || process.argv[1]?.replaceAll("\\", "/").endsWith("seed-qa-workspace.mjs")) {
    const coreDbPath = process.env.SHINRAI_DB_PATH || "./.dev-data/shinrai.db";
    const summary = seedQaWorkspace(coreDbPath);
    console.log(`[seed-qa] ${coreDbPath}:`, JSON.stringify(summary));
}

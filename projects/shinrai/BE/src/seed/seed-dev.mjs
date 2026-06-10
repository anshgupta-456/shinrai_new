/**
 * seed-dev.mjs — seed a corporate tenant + an education tenant with distinct
 * chats/files so the separation + store smokes are NON-VACUOUS.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Writes through the same ns-gated handle the routes use, so the seeded rows are
 * stamped with (tenant_id, product) exactly as production. Run against a temp
 * SHINRAI_DB_PATH for hermetic smokes; against ./.dev-data/shinrai.db for dev.
 *
 * Usage: SHINRAI_DB_PATH=/tmp/seed.db node src/seed/seed-dev.mjs
 */
import { openDbAt } from "../db/shinraiDb.ts";

/** Corp + edu tenant ids (distinct principals). Brand-engraved fixtures. */
export const CORP_TENANT = "tenant-corp-0001";
export const EDU_TENANT = "tenant-edu-0001";
/** A SINGLE org that bought BOTH products → same tenant_id, two products. This is
 *  the fixture that makes the PRODUCT clause independently load-bearing: corp and
 *  edu rows here share a tenant, so ONLY `AND product = ?` separates them. Without
 *  it the separation smoke is vacuous on the product dimension (the distinct-tenant
 *  fixtures above would still separate via `AND tenant_id = ?` alone). */
export const SHARED_TENANT = "tenant-shared-0001";

/** Seed both namespaces into the DB at `dbPath`. Returns the opened db (caller
 *  closes) + a summary of what was written. */
export function seed(dbPath) {
    const db = openDbAt(dbPath);

    // ── Corporate namespace ────────────────────────────────────────────────
    const corp = db.open(CORP_TENANT, "corporate");
    corp.upsertChat({
        chat_id: "corp-chat-1",
        title: "Sato Trading — vendor review (APPI)",
        last_turn_preview: "Drafted the data-transfer register reply.",
    });
    corp.upsertChat({
        chat_id: "corp-chat-2",
        title: "Q2 board meeting prep",
        last_turn_preview: "Summarized the minutes.",
    });
    corp.insertFile({
        file_id: "corp-file-1",
        name: "個人情報保護法ガイドライン（PPC）.pdf",
        kind: "pdf",
        folder: "/legal",
        size_bytes: 482_113,
    });
    corp.insertFile({
        file_id: "corp-file-2",
        name: "Vendor transfer register template.docx",
        kind: "doc",
        folder: "/legal",
        size_bytes: 24_576,
    });

    // ── Education namespace ─────────────────────────────────────────────────
    const edu = db.open(EDU_TENANT, "education");
    edu.upsertChat({
        chat_id: "edu-chat-1",
        title: "Grade essay set 3 vs rubric",
        last_turn_preview: "Prepared 12 grades for approval.",
    });
    edu.insertFile({
        file_id: "edu-file-1",
        name: "中間試験_問題用紙.pdf",
        kind: "pdf",
        folder: "/exams",
        size_bytes: 153_902,
    });

    // ── Shared tenant: ONE org, BOTH products (same tenant_id) ──────────────
    // The product clause is the ONLY thing separating these two rows.
    const sharedCorp = db.open(SHARED_TENANT, "corporate");
    sharedCorp.upsertChat({
        chat_id: "shared-corp-chat-1",
        title: "HR — onboarding email (corporate side)",
        last_turn_preview: "Drafted the welcome email.",
    });
    sharedCorp.insertFile({
        file_id: "shared-corp-file-1",
        name: "就業規則.pdf",
        kind: "pdf",
        folder: "/hr",
        size_bytes: 91_000,
    });
    const sharedEdu = db.open(SHARED_TENANT, "education");
    sharedEdu.upsertChat({
        chat_id: "shared-edu-chat-1",
        title: "Make a quiz from chapter 4 (education side)",
        last_turn_preview: "Drafted 10 questions.",
    });
    sharedEdu.insertFile({
        file_id: "shared-edu-file-1",
        name: "第4章_答案.pdf",
        kind: "pdf",
        folder: "/answers",
        size_bytes: 64_500,
    });

    return {
        db,
        summary: {
            corporate: { tenant: CORP_TENANT, chats: corp.listChats().length, files: corp.listFiles().length },
            education: { tenant: EDU_TENANT, chats: edu.listChats().length, files: edu.listFiles().length },
            shared: {
                tenant: SHARED_TENANT,
                corp_chats: sharedCorp.listChats().length,
                edu_chats: sharedEdu.listChats().length,
            },
        },
    };
}

// CLI entry: seed the env-pointed DB.
if (import.meta.url === `file://${process.argv[1]}`) {
    const dbPath = process.env.SHINRAI_DB_PATH || "./.dev-data/shinrai.db";
    const { db, summary } = seed(dbPath);
    db.close();
    console.log(`[seed] ${dbPath}:`, JSON.stringify(summary));
}

/**
 * Factory RFQ case store — tenant/product scoped on factory DB plane.
 */
import { randomUUID } from "node:crypto";
import type Database from "better-sqlite3";
import { getFactoryDb } from "../db/shinraiDb.ts";
import type { Product } from "./product.ts";
import {
    ensureFactoryCaseSchema,
    type FactoryCaseEventRow,
    type FactoryCaseFileRow,
    type FactoryCaseRow,
    type FactoryCaseStage,
    type FactoryCaseTier,
    type FactoryQuoteEstimate,
} from "./factoryCaseSchema.ts";

function dbRaw(): Database.Database {
    const factoryDb = getFactoryDb() as unknown as { db: Database.Database };
    return factoryDb.db;
}

export function initFactoryCaseStore(): void {
    ensureFactoryCaseSchema(dbRaw());
}

function nowIso(): string {
    return new Date().toISOString();
}

function caseIdForDate(d = new Date()): string {
    const y = d.getUTCFullYear();
    const m = String(d.getUTCMonth() + 1).padStart(2, "0");
    const day = String(d.getUTCDate()).padStart(2, "0");
    const suffix = randomUUID().slice(0, 4).toUpperCase();
    return `RFQ-${y}-${m}${day}-${suffix}`;
}

function eventId(): string {
    return `evt-${randomUUID()}`;
}

export type FactoryCaseSummary = {
    case_id: string;
    customer_en: string;
    customer_ja: string;
    title_en: string;
    title_ja: string;
    tier: FactoryCaseTier;
    stage: FactoryCaseStage;
    priority: "low" | "normal" | "high";
    due: string;
    progress_en: string;
    progress_ja: string;
    file_count: number;
    thread_id: string | null;
    job_id: string | null;
    updated_at: string;
};

export type FactoryCaseDetail = FactoryCaseRow & {
    files: FactoryCaseFileRow[];
    events: FactoryCaseEventRow[];
    quote_estimate: FactoryQuoteEstimate | null;
};

export type FactoryWorkflowStats = {
    stages: Record<FactoryCaseStage, number>;
    drawing_threads_unlinked: number;
    pending_approvals: number;
};

export function buildQuoteEstimate(brief: string): FactoryQuoteEstimate {
    const seed = [...brief].reduce((a, c) => a + c.charCodeAt(0), 0) || 100;
    const qtyMatch = brief.match(/(?:qty|数量)\s*[:：]?\s*(\d+)/i);
    const qty = qtyMatch ? Math.max(1, Number(qtyMatch[1])) : 50;
    const material = 1800 + (seed % 900) + qty * 12;
    const processing = 3200 + (seed % 1200) + qty * 18;
    const surface = brief.match(/surface|表面/i) ? 0 : 800 + (seed % 400);
    const inspection = 400 + (seed % 300);
    const overhead = Math.round((material + processing + surface + inspection) * 0.12);
    const subtotal = material + processing + surface + inspection + overhead;
    const tax = Math.round(subtotal * 0.1);
    return {
        currency: "JPY",
        lines: [
            { key: "material", label_en: "Material cost", label_ja: "材料費", amount: material },
            { key: "processing", label_en: "Processing cost", label_ja: "加工費", amount: processing },
            { key: "surface", label_en: "Surface treatment", label_ja: "表面処理", amount: surface },
            { key: "inspection", label_en: "Inspection", label_ja: "検査", amount: inspection },
            { key: "overhead", label_en: "Overhead", label_ja: "間接費", amount: overhead },
        ],
        subtotal,
        tax,
        total: subtotal + tax,
        lead_time_days: 5 + (seed % 6),
    };
}

function parseQuoteEstimate(raw: string | null): FactoryQuoteEstimate | null {
    if (!raw?.trim()) return null;
    try {
        return JSON.parse(raw) as FactoryQuoteEstimate;
    } catch {
        return null;
    }
}

function appendEvent(
    db: Database.Database,
    tenantId: string,
    product: Product,
    caseId: string,
    kind: string,
    detailEn: string,
    detailJa: string,
): void {
    db.prepare(
        `INSERT INTO factory_case_events
         (event_id, case_id, tenant_id, product, kind, detail_en, detail_ja, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
    ).run(eventId(), caseId, tenantId, product, kind, detailEn, detailJa, nowIso());
}

export function listFactoryCases(tenantId: string, product: Product, limit = 50): FactoryCaseSummary[] {
    initFactoryCaseStore();
    const db = dbRaw();
    const rows = db
        .prepare(
            `SELECT c.*,
                    (SELECT COUNT(*) FROM factory_case_files f
                     WHERE f.tenant_id = c.tenant_id AND f.product = c.product AND f.case_id = c.case_id) AS file_count
             FROM factory_rfq_cases c
             WHERE c.tenant_id = ? AND c.product = ?
             ORDER BY c.updated_at DESC
             LIMIT ?`,
        )
        .all(tenantId, product, limit) as Array<FactoryCaseRow & { file_count: number }>;

    return rows.map((r) => ({
        case_id: r.case_id,
        customer_en: r.customer_en,
        customer_ja: r.customer_ja,
        title_en: r.title_en,
        title_ja: r.title_ja,
        tier: r.tier as FactoryCaseTier,
        stage: r.stage as FactoryCaseStage,
        priority: r.priority as FactoryCaseSummary["priority"],
        due: r.due,
        progress_en: r.progress_en,
        progress_ja: r.progress_ja,
        file_count: r.file_count,
        thread_id: r.thread_id,
        job_id: r.job_id,
        updated_at: r.updated_at,
    }));
}

export function getFactoryCase(tenantId: string, product: Product, caseId: string): FactoryCaseDetail | null {
    initFactoryCaseStore();
    const db = dbRaw();
    const row = db
        .prepare(`SELECT * FROM factory_rfq_cases WHERE tenant_id = ? AND product = ? AND case_id = ?`)
        .get(tenantId, product, caseId) as FactoryCaseRow | undefined;
    if (!row) return null;

    const files = db
        .prepare(
            `SELECT * FROM factory_case_files
             WHERE tenant_id = ? AND product = ? AND case_id = ?
             ORDER BY created_at ASC`,
        )
        .all(tenantId, product, caseId) as FactoryCaseFileRow[];

    const events = db
        .prepare(
            `SELECT * FROM factory_case_events
             WHERE tenant_id = ? AND product = ? AND case_id = ?
             ORDER BY created_at DESC
             LIMIT 40`,
        )
        .all(tenantId, product, caseId) as FactoryCaseEventRow[];

    return {
        ...row,
        files,
        events,
        quote_estimate: parseQuoteEstimate(row.quote_estimate_json),
    };
}

export type CreateFactoryCaseInput = {
    customer_en: string;
    customer_ja: string;
    title_en: string;
    title_ja: string;
    tier?: FactoryCaseTier;
    priority?: "low" | "normal" | "high";
    due?: string;
    owner_en?: string;
    owner_ja?: string;
    thread_id?: string | null;
    progress_en?: string;
    progress_ja?: string;
};

export function createFactoryCase(
    tenantId: string,
    product: Product,
    input: CreateFactoryCaseInput,
): FactoryCaseDetail {
    initFactoryCaseStore();
    const db = dbRaw();
    const caseId = caseIdForDate();
    const ts = nowIso();
    const due =
        input.due?.trim() ||
        new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);

    db.prepare(
        `INSERT INTO factory_rfq_cases (
            case_id, tenant_id, product,
            customer_en, customer_ja, title_en, title_ja,
            tier, stage, priority, due,
            owner_en, owner_ja, progress_en, progress_ja,
            thread_id, job_id, quote_brief, quote_draft_md, quote_estimate_json,
            created_at, updated_at
        ) VALUES (
            ?, ?, ?,
            ?, ?, ?, ?,
            ?, 'drawings', ?, ?,
            ?, ?, ?, ?,
            ?, NULL, NULL, NULL, NULL,
            ?, ?
        )`,
    ).run(
        caseId,
        tenantId,
        product,
        input.customer_en,
        input.customer_ja,
        input.title_en,
        input.title_ja,
        input.tier ?? "standard",
        input.priority ?? "normal",
        due,
        input.owner_en ?? "Operator",
        input.owner_ja ?? "オペレーター",
        input.progress_en ?? "Case folder created",
        input.progress_ja ?? "案件フォルダ作成済み",
        input.thread_id ?? null,
        ts,
        ts,
    );

    appendEvent(
        db,
        tenantId,
        product,
        caseId,
        "case_created",
        "RFQ case folder created.",
        "RFQ案件フォルダを作成しました。",
    );

    if (input.thread_id) {
        appendEvent(
            db,
            tenantId,
            product,
            caseId,
            "email_linked",
            "Drawing email thread linked to case.",
            "図面メールスレッドを案件に紐付けました。",
        );
    }

    return getFactoryCase(tenantId, product, caseId)!;
}

export type PatchFactoryCaseInput = {
    stage?: FactoryCaseStage;
    progress_en?: string;
    progress_ja?: string;
    job_id?: string | null;
    quote_brief?: string | null;
    quote_draft_md?: string | null;
    quote_estimate?: FactoryQuoteEstimate | null;
};

export function patchFactoryCase(
    tenantId: string,
    product: Product,
    caseId: string,
    patch: PatchFactoryCaseInput,
): FactoryCaseDetail | null {
    initFactoryCaseStore();
    const db = dbRaw();
    const existing = getFactoryCase(tenantId, product, caseId);
    if (!existing) return null;

    const stage = patch.stage ?? existing.stage;
    const progressEn = patch.progress_en ?? existing.progress_en;
    const progressJa = patch.progress_ja ?? existing.progress_ja;
    const jobId = patch.job_id !== undefined ? patch.job_id : existing.job_id;
    const quoteBrief = patch.quote_brief !== undefined ? patch.quote_brief : existing.quote_brief;
    const quoteDraft = patch.quote_draft_md !== undefined ? patch.quote_draft_md : existing.quote_draft_md;
    const quoteEstimateJson =
        patch.quote_estimate !== undefined
            ? patch.quote_estimate
                ? JSON.stringify(patch.quote_estimate)
                : null
            : existing.quote_estimate_json;

    db.prepare(
        `UPDATE factory_rfq_cases SET
            stage = ?, progress_en = ?, progress_ja = ?,
            job_id = ?, quote_brief = ?, quote_draft_md = ?, quote_estimate_json = ?,
            updated_at = ?
         WHERE tenant_id = ? AND product = ? AND case_id = ?`,
    ).run(
        stage,
        progressEn,
        progressJa,
        jobId,
        quoteBrief,
        quoteDraft,
        quoteEstimateJson,
        nowIso(),
        tenantId,
        product,
        caseId,
    );

    if (patch.stage && patch.stage !== existing.stage) {
        appendEvent(
            db,
            tenantId,
            product,
            caseId,
            "stage_changed",
            `Stage moved to ${patch.stage}.`,
            `ステージを ${patch.stage} へ更新しました。`,
        );
    }
    if (patch.job_id && patch.job_id !== existing.job_id) {
        appendEvent(
            db,
            tenantId,
            product,
            caseId,
            "cad_job_linked",
            "CAD review job linked.",
            "CAD確認ジョブを紐付けました。",
        );
    }
    if (patch.quote_draft_md && patch.quote_draft_md !== existing.quote_draft_md) {
        appendEvent(
            db,
            tenantId,
            product,
            caseId,
            "quote_drafted",
            "Mitsumori draft saved on case.",
            "見積ドラフトを案件に保存しました。",
        );
    }

    return getFactoryCase(tenantId, product, caseId);
}

export function linkFactoryCaseFile(
    tenantId: string,
    product: Product,
    caseId: string,
    file: { file_id: string; name: string; kind: string; folder_slot?: string },
): FactoryCaseDetail | null {
    initFactoryCaseStore();
    const db = dbRaw();
    if (!getFactoryCase(tenantId, product, caseId)) return null;

    db.prepare(
        `INSERT OR REPLACE INTO factory_case_files
         (case_id, tenant_id, product, file_id, folder_slot, name, kind, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
    ).run(
        caseId,
        tenantId,
        product,
        file.file_id,
        file.folder_slot ?? "02_drawings",
        file.name,
        file.kind,
        nowIso(),
    );

    patchFactoryCase(tenantId, product, caseId, {
        stage: "files",
        progress_en: "Files indexed into case folder.",
        progress_ja: "案件フォルダへファイルを索引しました。",
    });

    appendEvent(
        db,
        tenantId,
        product,
        caseId,
        "file_linked",
        `Linked file ${file.name}.`,
        `ファイル ${file.name} を紐付けました。`,
    );

    return getFactoryCase(tenantId, product, caseId);
}

export function factoryWorkflowStats(
    tenantId: string,
    product: Product,
    opts: { drawingThreads?: number; linkedThreadIds?: string[]; pendingApprovals?: number },
): FactoryWorkflowStats {
    initFactoryCaseStore();
    const db = dbRaw();
    const stages: Record<FactoryCaseStage, number> = {
        email: 0,
        drawings: 0,
        files: 0,
        sketch: 0,
        quotes: 0,
        approvals: 0,
    };

    const rows = db
        .prepare(
            `SELECT stage, COUNT(*) AS n FROM factory_rfq_cases
             WHERE tenant_id = ? AND product = ?
             GROUP BY stage`,
        )
        .all(tenantId, product) as Array<{ stage: FactoryCaseStage; n: number }>;

    for (const r of rows) {
        if (r.stage in stages) stages[r.stage] = r.n;
    }

    const linked = new Set(opts.linkedThreadIds ?? []);
    const unlinked = Math.max(0, (opts.drawingThreads ?? 0) - linked.size);

    return {
        stages,
        drawing_threads_unlinked: unlinked + stages.email,
        pending_approvals: opts.pendingApprovals ?? 0,
    };
}

export function seedDemoCasesIfEmpty(tenantId: string, product: Product): void {
    initFactoryCaseStore();
    const existing = listFactoryCases(tenantId, product, 1);
    if (existing.length > 0) return;

    const demos: CreateFactoryCaseInput[] = [
        {
            customer_en: "Sample Manufacturing Co., Ltd.",
            customer_ja: "株式会社サンプル製作所",
            title_en: "Plate bracket, SS400, qty 50",
            title_ja: "プレートブラケット、SS400、50個",
            tier: "easy",
            priority: "high",
            due: new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10),
            progress_en: "Hole positions need operator confirmation before CAD release.",
            progress_ja: "CAD確定前に穴位置の確認が必要です。",
        },
        {
            customer_en: "Tanaka Precision Co., Ltd.",
            customer_ja: "田中精密株式会社",
            title_en: "Multi-view machined cover, qty 20",
            title_ja: "多面加工カバー、20個",
            tier: "standard",
            progress_en: "Order sheet and drawing pages must be linked before quoting.",
            progress_ja: "見積前に注文書ページと図面ページの紐付けが必要です。",
        },
        {
            customer_en: "Kobe Industrial Works",
            customer_ja: "神戸インダストリアル",
            title_en: "Assembly packet with tolerances",
            title_ja: "公差付き組立パケット",
            tier: "complex",
            progress_en: "Material, heat treatment, and subcontract assumptions need review.",
            progress_ja: "材質、熱処理、外注工程の前提確認が必要です。",
        },
    ];

    for (const demo of demos) {
        createFactoryCase(tenantId, product, demo);
    }
}

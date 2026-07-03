/**
 * Factory RFQ case persistence — exhibition workflow layer.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type Database from "better-sqlite3";

export type FactoryCaseStage =
    | "email"
    | "drawings"
    | "files"
    | "sketch"
    | "quotes"
    | "approvals";

export type FactoryCaseTier = "easy" | "standard" | "complex";

export type FactoryQuoteLine = {
    key: string;
    label_en: string;
    label_ja: string;
    amount: number;
};

export type FactoryQuoteEstimate = {
    lines: FactoryQuoteLine[];
    subtotal: number;
    tax: number;
    total: number;
    lead_time_days: number;
    currency: "JPY";
};

export type FactoryCaseRow = {
    case_id: string;
    tenant_id: string;
    product: string;
    customer_en: string;
    customer_ja: string;
    title_en: string;
    title_ja: string;
    tier: FactoryCaseTier;
    stage: FactoryCaseStage;
    priority: "low" | "normal" | "high";
    due: string;
    owner_en: string;
    owner_ja: string;
    progress_en: string;
    progress_ja: string;
    thread_id: string | null;
    job_id: string | null;
    quote_brief: string | null;
    quote_draft_md: string | null;
    quote_estimate_json: string | null;
    created_at: string;
    updated_at: string;
};

export type FactoryCaseFileRow = {
    case_id: string;
    tenant_id: string;
    product: string;
    file_id: string;
    folder_slot: string;
    name: string;
    kind: string;
    created_at: string;
};

export type FactoryCaseEventRow = {
    event_id: string;
    case_id: string;
    tenant_id: string;
    product: string;
    kind: string;
    detail_en: string;
    detail_ja: string;
    created_at: string;
};

export function ensureFactoryCaseSchema(db: Database.Database): void {
    db.exec(`
        CREATE TABLE IF NOT EXISTS factory_rfq_cases (
            case_id              TEXT NOT NULL,
            tenant_id            TEXT NOT NULL,
            product              TEXT NOT NULL,
            customer_en          TEXT NOT NULL DEFAULT '',
            customer_ja          TEXT NOT NULL DEFAULT '',
            title_en             TEXT NOT NULL DEFAULT '',
            title_ja             TEXT NOT NULL DEFAULT '',
            tier                 TEXT NOT NULL DEFAULT 'standard',
            stage                TEXT NOT NULL DEFAULT 'drawings',
            priority             TEXT NOT NULL DEFAULT 'normal',
            due                  TEXT NOT NULL DEFAULT '',
            owner_en             TEXT NOT NULL DEFAULT '',
            owner_ja             TEXT NOT NULL DEFAULT '',
            progress_en          TEXT NOT NULL DEFAULT '',
            progress_ja          TEXT NOT NULL DEFAULT '',
            thread_id            TEXT,
            job_id               TEXT,
            quote_brief          TEXT,
            quote_draft_md       TEXT,
            quote_estimate_json  TEXT,
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, case_id)
        );
        CREATE INDEX IF NOT EXISTS factory_rfq_cases_stage
            ON factory_rfq_cases (tenant_id, product, stage, updated_at DESC);

        CREATE TABLE IF NOT EXISTS factory_case_files (
            case_id       TEXT NOT NULL,
            tenant_id     TEXT NOT NULL,
            product       TEXT NOT NULL,
            file_id       TEXT NOT NULL,
            folder_slot   TEXT NOT NULL DEFAULT '02_drawings',
            name          TEXT NOT NULL DEFAULT '',
            kind          TEXT NOT NULL DEFAULT 'doc',
            created_at    TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, case_id, file_id)
        );

        CREATE TABLE IF NOT EXISTS factory_case_events (
            event_id      TEXT NOT NULL,
            case_id       TEXT NOT NULL,
            tenant_id     TEXT NOT NULL,
            product       TEXT NOT NULL,
            kind          TEXT NOT NULL,
            detail_en     TEXT NOT NULL DEFAULT '',
            detail_ja     TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL,
            PRIMARY KEY (tenant_id, product, event_id)
        );
        CREATE INDEX IF NOT EXISTS factory_case_events_case
            ON factory_case_events (tenant_id, product, case_id, created_at DESC);
    `);
}

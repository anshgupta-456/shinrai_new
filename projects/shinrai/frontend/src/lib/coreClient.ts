import { normalizeSuggestions, type AssistantSuggestion } from "./assistantSuggestions";
import type { Product, Locale } from "./i18n";
import { isJwtExpired } from "./sessionAuth";
import type { AnswerCitation, CitationVerification } from "@core-events";

export type { AssistantSuggestion };

const PRODUCT_HEADER = "x-shinrai-product";

/** Resolved Core-BE origin for direct browser calls (ingest, factory poll). */
function resolveApiBase(): string {
    if (process.env.NEXT_PUBLIC_SHINRAI_API_BASE) {
        return process.env.NEXT_PUBLIC_SHINRAI_API_BASE.replace(/\/+$/, "");
    }
    if (typeof window !== "undefined") {
        const h = window.location.hostname;
        if (h === "localhost" || h === "127.0.0.1") {
            // Match next.config `CORE_API_PROXY_TARGET` default (product plane :3001).
            return "http://127.0.0.1:3001";
        }
    }
    return "https://shinrai-api.shristyverse.com";
}

export interface ApiOptions {
    token: string;
    product: Product;
    /** UI chrome locale — summaries and reader overview follow this, not email body language. */
    locale?: Locale;
    signal?: AbortSignal;
}

let unauthorizedHandler: (() => void) | null = null;
let authBlocked = false;

/** Register a fail-closed handler for expired/invalid sessions (clear + redirect). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
    unauthorizedHandler = handler;
}

/** Call after a fresh login so API calls resume. */
export function resetAuthBlock(): void {
    authBlocked = false;
}

export async function switchProduct(
    token: string,
    product: Product,
): Promise<{ token: string; tenantId: string; product: Product }> {
    let base = resolveApiBase();
    if (typeof window === "undefined" && process.env.NEXT_PUBLIC_SHINRAI_API_BASE) {
        base = process.env.NEXT_PUBLIC_SHINRAI_API_BASE.replace(/\/+$/, "");
    }
    const res = await fetch(`${base}/auth/switch-product`, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ product }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`switch-product ${res.status}`);
    const data = (await res.json()) as { token: string; tenantId: string; product: Product };
    resetAuthBlock();
    return data;
}

/** True after the first 401 — further agent calls are suppressed client-side. */
export function isAuthBlocked(): boolean {
    return authBlocked;
}

function notifyUnauthorized(): void {
    if (authBlocked) return;
    authBlocked = true;
    unauthorizedHandler?.();
}

/** Local dev talks to Core-BE directly (CORS allow-listed); production uses same-origin /agent rewrite. */
function resolveAgentUrl(path: string): string {
    if (typeof window === "undefined" || !path.startsWith("/")) return path;
    const h = window.location.hostname;
    if (h === "localhost" || h === "127.0.0.1") {
        return `${resolveApiBase()}${path}`;
    }
    if (process.env.NEXT_PUBLIC_SHINRAI_API_BASE) {
        return `${resolveApiBase()}${path}`;
    }
    return path;
}

async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    if (authBlocked) {
        return new Response(JSON.stringify({ error: "unauthorized" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
        });
    }
    const authHeader = init?.headers
        ? new Headers(init.headers).get("authorization")
        : null;
    const token = authHeader?.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
    if (token && isJwtExpired(token)) {
        notifyUnauthorized();
        return new Response(JSON.stringify({ error: "unauthorized", message: "expired token" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
        });
    }
    const url = typeof input === "string" ? resolveAgentUrl(input) : input;
    const res = await fetch(url, init);
    if (res.status === 401) notifyUnauthorized();
    return res;
}

function headers(opts: ApiOptions): HeadersInit {
    return {
        Authorization: `Bearer ${opts.token}`,
        [PRODUCT_HEADER]: opts.product,
        "Content-Type": "application/json",
    };
}

export interface ChatRow {
    chat_id: string;
    title: string;
    last_turn_preview?: string;
    updated_at?: string;
}

export interface ApprovalRow {
    draft_id: string;
    action_kind: string;
    title: string;
    summary: string;
    status: string;
    created_at?: string;
    expires_at?: string;
    /** Advisory JSON (grading consistency, evidence verdict) — display only. */
    meta?: string;
    /** The SIGNED body of the draft, server-verified, for review before sealing.
     *  The moat token itself never reaches the client. */
    body?: Record<string, string>;
    /** True when the body could not be verified — the card says so rather than
     *  rendering an empty draft. */
    body_unavailable?: boolean;
}

export async function listChats(opts: ApiOptions): Promise<ChatRow[]> {
    const res = await apiFetch("/agent/chats", { headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`listChats ${res.status}`);
    const data = (await res.json()) as { chats: ChatRow[] };
    return data.chats;
}

export async function upsertChat(
    opts: ApiOptions,
    chat: { chat_id: string; title: string },
): Promise<ChatRow> {
    const res = await apiFetch("/agent/chats", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify(chat),
    });
    if (!res.ok) throw new Error(`upsertChat ${res.status}`);
    const data = (await res.json()) as { chat: ChatRow };
    return data.chat;
}


export interface TurnRow {
    seq: number;
    role: "user" | "assistant";
    content: string;
    persona: string;
    created_at: string;
    /** The turn's resolved sources, persisted so [n] chips survive a reload. */
    citations?: AnswerCitation[];
    /** The verdicts as computed at turn time (never recomputed on read). */
    verifications?: Array<{ ref: number; status: string; trust_score?: number }>;
    /** What the runtime measured for this answer, stored with the turn (null when none).
     *  Read it with `hydrateRunStats` (lib/runStats), which re-checks every field. */
    run_stats?: unknown;
    /** What the run did, step by step, stored with the turn (null when none).
     *  Read it with `hydrateTrajectory` (lib/trajectoryView), which re-checks every field. */
    trajectory?: unknown;
}

export async function getChatTurns(opts: ApiOptions, chatId: string): Promise<TurnRow[]> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/turns`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`getChatTurns ${res.status}`);
    const data = (await res.json()) as { turns: TurnRow[] };
    return data.turns;
}

export async function renameChat(opts: ApiOptions, chatId: string, title: string): Promise<void> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}`, {
        method: "PATCH",
        headers: headers(opts),
        body: JSON.stringify({ title }),
    });
    if (!res.ok) throw new Error(`renameChat ${res.status}`);
}

export async function deleteChat(opts: ApiOptions, chatId: string): Promise<void> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}`, {
        method: "DELETE",
        headers: headers(opts),
    });
    if (!res.ok && res.status !== 404) throw new Error(`deleteChat ${res.status}`);
}


export interface FileRow {
    file_id: string;
    name: string;
    kind: string;
    folder: string;
    size_bytes: number;
    created_at: string;
    meta: string;
}

export async function listFiles(opts: ApiOptions): Promise<FileRow[]> {
    return (await listFilesWithCapabilities(opts)).files;
}

/** The file list plus what the BE can do about a poor reading: `weakPageVision` = the vision lane that re-reads weak pages is on. */
export async function listFilesWithCapabilities(opts: ApiOptions): Promise<{ files: FileRow[]; weakPageVision: boolean }> {
    const res = await apiFetch("/agent/files", { headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`listFiles ${res.status}`);
    const data = (await res.json()) as { files: FileRow[]; weak_page_vision?: boolean };
    return { files: data.files, weakPageVision: data.weak_page_vision === true };
}

export async function deleteFile(opts: ApiOptions, fileId: string): Promise<void> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}`, {
        method: "DELETE",
        headers: headers(opts),
    });
    if (!res.ok && res.status !== 404) throw new Error(`deleteFile ${res.status}`);
}

/**
 * "Read again": the BE runs the same document job an upload runs, from the original it kept, in the same row. Resolves once the
 * job is QUEUED (202) — the row's status then moves through processing → done; the caller watches the list. Throws with the
 * BE's reason ("already_processing", "original_missing", "not_a_document") so the page can say why.
 */
export async function rereadFile(opts: ApiOptions, fileId: string): Promise<void> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/reread`, {
        method: "POST",
        headers: headers(opts),
    });
    if (res.status === 401) notifyUnauthorized();
    if (res.status === 202) return;
    let reason = `reread ${res.status}`;
    try {
        const body = (await res.json()) as { error?: unknown };
        if (typeof body.error === "string") reason = body.error;
    } catch {
        /* keep the status */
    }
    throw new Error(reason);
}

export type UnlockFailure = "wrong_password" | "parser_unavailable" | "not_locked" | "processing" | "original_missing" | "failed";

/**
 * Open a password-protected PDF (a bank or depository statement) with the password the owner typed and read it. The password
 * goes in the request BODY, once; the BE does not store or log it. Resolves when reading is QUEUED (202), with how many OTHER locked
 * files the same password also opened; rejects with an UnlockFailure so the page can say why. Never put the password in a URL.
 */
export async function unlockFile(
    opts: ApiOptions,
    fileId: string,
    password: string,
    alsoTryOthers: boolean,
): Promise<{ alsoUnlocked: number; alsoWrongPassword: number }> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/unlock`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ password, also_try_others: alsoTryOthers }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (res.status === 202) {
        const body = (await res.json().catch(() => ({}))) as { also_unlocked?: number; also_wrong_password?: number };
        return { alsoUnlocked: body.also_unlocked ?? 0, alsoWrongPassword: body.also_wrong_password ?? 0 };
    }
    let reason: UnlockFailure = "failed";
    try {
        const body = (await res.json()) as { error?: unknown };
        if (body.error === "wrong_password") reason = "wrong_password";
        else if (body.error === "parser_unavailable" || res.status === 503) reason = "parser_unavailable";
        else if (body.error === "not_locked" || body.error === "processing" || body.error === "original_missing") reason = body.error;
    } catch {
        if (res.status === 503) reason = "parser_unavailable";
    }
    throw new Error(reason);
}

export async function approveKnowledge(opts: ApiOptions, fileId: string): Promise<FileRow> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/knowledge-approve`, {
        method: "POST",
        headers: headers(opts),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`knowledge-approve ${res.status}`);
    const data = (await res.json()) as { file: FileRow };
    return data.file;
}

/** Direct API origin — bypasses the Next.js rewrite (long ingest/OCR uploads
 *  hang up the FE proxy with ECONNRESET → opaque "500 Internal Server Error"). */
export function agentApiBase(): string {
    if (typeof window === "undefined") return "";
    return resolveApiBase();
}

/** Lightweight probe — uses the same-origin /health rewrite in dev. */
export async function pingHealth(): Promise<boolean> {
    try {
        const res = await fetch("/health", { cache: "no-store" });
        return res.ok;
    } catch {
        return false;
    }
}

export type IngestProgressResult = {
    file: FileRow;
    chunks_indexed: number;
    processing?: boolean;
    transcribing?: boolean;
};

/** XHR upload with progress — same contract as ingestFile (raw body + ?filename=&async=1). */
export function ingestFileWithProgress(
    opts: ApiOptions,
    file: File,
    onProgress: (pct: number) => void,
    kind?: string,
): Promise<IngestProgressResult> {
    return new Promise((resolve, reject) => {
        const q = new URLSearchParams({ filename: file.name, async: "1" });
        if (kind) q.set("kind", kind);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${agentApiBase()}/agent/ingest?${q}`);
        xhr.setRequestHeader("Authorization", `Bearer ${opts.token}`);
        xhr.setRequestHeader(PRODUCT_HEADER, opts.product);
        xhr.upload.addEventListener("progress", (e) => {
            if (e.lengthComputable && e.total > 0) {
                onProgress(Math.min(100, Math.round((e.loaded / e.total) * 100)));
            } else if (e.loaded > 0) {
                onProgress(50);
            }
        });
        xhr.addEventListener("load", () => {
            if (xhr.status === 401) {
                notifyUnauthorized();
                reject(new Error("ingest 401"));
                return;
            }
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    onProgress(100);
                    resolve(JSON.parse(xhr.responseText) as IngestProgressResult);
                } catch {
                    reject(new Error("ingest parse error"));
                }
                return;
            }
            reject(new Error(`ingest ${xhr.status}: ${String(xhr.responseText).slice(0, 160)}`));
        });
        xhr.addEventListener("error", () => reject(new Error("ingest network error")));
        xhr.addEventListener("abort", () => reject(new Error("ingest aborted")));
        xhr.send(file);
    });
}

/** Factory sketch routes — always hit core-be directly (poll can run 7+ min). */
function factoryApiUrl(path: string): string {
    const base = agentApiBase().replace(/\/+$/, "");
    const suffix = path.startsWith("/") ? path : `/${path}`;
    return `${base}/agent/factory${suffix}`;
}

async function factoryAuthHeaders(opts: ApiOptions, extra?: HeadersInit): Promise<Headers> {
    const headers = new Headers(extra);
    headers.set("Authorization", `Bearer ${opts.token}`);
    headers.set(PRODUCT_HEADER, opts.product);
    return headers;
}

async function factoryFetch(opts: ApiOptions, path: string, init?: RequestInit): Promise<Response> {
    if (authBlocked) {
        return new Response(JSON.stringify({ error: "unauthorized" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
        });
    }
    const token = opts.token;
    if (token && isJwtExpired(token)) {
        notifyUnauthorized();
        return new Response(JSON.stringify({ error: "unauthorized", message: "expired token" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
        });
    }
    const headers = await factoryAuthHeaders(opts, init?.headers);
    const res = await fetch(factoryApiUrl(path), { ...init, headers });
    if (res.status === 401) notifyUnauthorized();
    return res;
}

function isTransientFactoryNetworkError(err: unknown): boolean {
    if (!(err instanceof Error)) return false;
    return /failed to fetch|load failed|networkerror|network request failed/i.test(err.message);
}

async function readFactoryJson<T>(res: Response): Promise<T> {
    const ct = res.headers.get("content-type") || "";
    if (!ct.includes("json")) {
        const snippet = (await res.text()).slice(0, 160);
        throw new Error(
            snippet.trimStart().startsWith("<")
                ? `API returned HTML instead of JSON (${res.status}) — session or API base may be wrong`
                : `API error ${res.status}: ${snippet}`,
        );
    }
    return (await res.json()) as T;
}

/** Upload raw bytes → BE parses via the ingest sidecar + indexes GBrain. */
export async function ingestFile(
    opts: ApiOptions,
    file: File,
    kind?: string,
): Promise<{ file: FileRow; chunks_indexed: number }> {
    const q = new URLSearchParams({ filename: file.name });
    if (kind) q.set("kind", kind);
    q.set("async", "1");
    const url = `${agentApiBase()}/agent/ingest?${q}`;
    const res = await fetch(url, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/octet-stream",
        },
        body: file,
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) {
        const detail = await res.text();
        throw new Error(`ingest ${res.status}: ${detail.slice(0, 160)}`);
    }
    return (await res.json()) as { file: FileRow; chunks_indexed: number };
}

export type FactoryToleranceRow = {
    id: string;
    type: string;
    target: string;
    requested: number;
    resolved: number | null;
    delta: number | null;
    ok: boolean;
    note: string;
};

export type FactoryJob = {
    id: string;
    status: string;
    updated_at?: string;
    readiness?: "draft" | "review_required" | "quote_ready";
    quote_ready?: boolean;
    artifact_state?: {
        scad?: boolean;
        stl?: boolean;
        step?: boolean;
        dxf?: boolean;
    };
    geometry_metrics?: { volume_mm3?: number; bounds_mm?: number[] } | null;
    scad?: string | null;
    errors?: string[];
    clarify?: Array<{ code: string; message_en: string; message_ja?: string }>;
    verify_report?: {
        ok: boolean;
        part_family?: string;
        score?: number;
        issues?: Array<{
            code: string;
            message_en: string;
            message_ja?: string;
            severity: "error" | "warn";
        }>;
    } | null;
    ir?: Record<string, unknown> | null;
    tolerance?: FactoryToleranceRow[] | null;
    spec_text?: { ja?: string; en?: string; text?: string } | null;
    mesh_available?: boolean;
    step_available?: boolean;
    dxf_available?: boolean;
    source_filename?: string | null;
    doc_lane?: string | null;
    doc_pages?: number | null;
    doc_chars?: number | null;
    part_catalog?: FactoryPartCandidate[];
    selected_part_id?: string | null;
    parent_job_id?: string | null;
    blocking_clarify_codes?: string[];
};

export type FactoryPartCandidate = {
    id: string;
    label: string;
    page: number;
    bbox?: number[] | null;
    ocr_excerpt?: string;
};

export type FactoryInstructResult = {
    status: "apply" | "confirm_required" | "unhandled" | "error";
    message_en?: string;
    message_ja?: string;
    instruction?: string;
    pending?: Array<{
        field: string;
        field_key: string;
        kind: string;
        from: unknown;
        to: unknown;
        needs_confirm: boolean;
    }>;
    applied?: Array<{ field: string; kind: string; from: unknown; to: unknown }>;
    ir?: Record<string, unknown>;
};

export type FactorySample = {
    id: string;
    title_en: string;
    title_ja: string;
    ocr_labels: string[];
};

export type FactorySampleCatalog = {
    corpus: string;
    default_id: string;
    sample_count: number;
    samples: FactorySample[];
};

export type FactorySourcePage = {
    page: number;
    widthPts: number;
    heightPts: number;
    dataUrl: string;
};

export async function renderFactorySourcePages(
    opts: ApiOptions,
    file: File,
): Promise<{ pageCount: number; truncated: boolean; pages: FactorySourcePage[] }> {
    const q = new URLSearchParams({ filename: file.name });
    const res = await factoryFetch(opts, `/source-pages?${q}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
    });
    const body = await readFactoryJson<{ pageCount: number; truncated: boolean; pages: FactorySourcePage[] }>(res);
    if (!res.ok) throw body;
    return body;
}

export type QuoteMatchRow = {
    id: string;
    score: number;
    excerpt: string;
    source_title: string;
    source_id: string;
    page: number | null;
};

export async function matchQuotes(
    opts: ApiOptions,
    brief: string,
): Promise<{ matches: QuoteMatchRow[]; note_en: string | null; note_ja: string | null }> {
    const res = await apiFetch("/agent/quotes/match", {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ brief, top_k: 3 }),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as {
        matches: QuoteMatchRow[];
        note_en: string | null;
        note_ja: string | null;
    };
    if (!res.ok) throw body;
    return body;
}

export async function draftQuote(
    opts: ApiOptions,
    brief: string,
    locale: Locale,
): Promise<{ draft_md: string; matches: QuoteMatchRow[]; note_en: string | null; note_ja: string | null }> {
    const res = await apiFetch("/agent/quotes/draft", {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ brief, locale, top_k: 5 }),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as {
        draft_md: string;
        matches: QuoteMatchRow[];
        note_en: string | null;
        note_ja: string | null;
    };
    if (!res.ok) throw body;
    return body;
}

export type DrawingThreadRow = {
    thread_id: string;
    subject: string;
    snippet: string;
    last_message_at: string;
    unread: boolean;
};

export type FactoryCaseStage =
    | "email"
    | "drawings"
    | "files"
    | "sketch"
    | "quotes"
    | "approvals";

export type FactoryCaseSummary = {
    case_id: string;
    customer_en: string;
    customer_ja: string;
    title_en: string;
    title_ja: string;
    tier: "easy" | "standard" | "complex";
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

export type FactoryCaseFile = {
    case_id: string;
    file_id: string;
    folder_slot: string;
    name: string;
    kind: string;
    created_at: string;
};

export type FactoryCaseEvent = {
    event_id: string;
    kind: string;
    detail_en: string;
    detail_ja: string;
    created_at: string;
};

export type FactoryCaseDetail = FactoryCaseSummary & {
    owner_en: string;
    owner_ja: string;
    quote_brief: string | null;
    quote_draft_md: string | null;
    files: FactoryCaseFile[];
    events: FactoryCaseEvent[];
    created_at: string;
};

export type FactoryWorkflowStats = {
    stages: Record<FactoryCaseStage, number>;
    drawing_threads_unlinked: number;
    pending_approvals: number;
};

export async function listFactoryCases(
    opts: ApiOptions,
    limit = 50,
): Promise<{ cases: FactoryCaseSummary[] }> {
    const res = await apiFetch(`/agent/factory/cases?limit=${limit}`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { cases: FactoryCaseSummary[] };
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactoryCaseStats(opts: ApiOptions): Promise<{ stats: FactoryWorkflowStats }> {
    const res = await apiFetch("/agent/factory/cases/stats", {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { stats: FactoryWorkflowStats };
    if (!res.ok) throw body;
    return body;
}

export async function getFactoryCase(opts: ApiOptions, caseId: string): Promise<{ case: FactoryCaseDetail }> {
    const res = await apiFetch(`/agent/factory/cases/${encodeURIComponent(caseId)}`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { case: FactoryCaseDetail };
    if (!res.ok) throw body;
    return body;
}

export async function createFactoryCaseFromThread(
    opts: ApiOptions,
    thread: Pick<DrawingThreadRow, "thread_id" | "subject">,
): Promise<{ case: FactoryCaseDetail }> {
    const res = await apiFetch("/agent/factory/cases/from-thread", {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ thread_id: thread.thread_id, subject: thread.subject }),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { case: FactoryCaseDetail };
    if (!res.ok) throw body;
    return body;
}

export async function linkFactoryCaseFile(
    opts: ApiOptions,
    caseId: string,
    file: Pick<FactoryCaseFile, "file_id" | "name" | "kind"> & { folder_slot?: string },
): Promise<{ case: FactoryCaseDetail }> {
    const res = await apiFetch(`/agent/factory/cases/${encodeURIComponent(caseId)}/files`, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify(file),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { case: FactoryCaseDetail };
    if (!res.ok) throw body;
    return body;
}

export async function patchFactoryCase(
    opts: ApiOptions,
    caseId: string,
    patch: Partial<{
        stage: FactoryCaseStage;
        job_id: string | null;
        progress_en: string;
        progress_ja: string;
        quote_brief: string | null;
        quote_draft_md: string | null;
    }>,
): Promise<{ case: FactoryCaseDetail }> {
    const res = await apiFetch(`/agent/factory/cases/${encodeURIComponent(caseId)}`, {
        method: "PATCH",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify(patch),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { case: FactoryCaseDetail };
    if (!res.ok) throw body;
    return body;
}

export async function draftFactoryCaseQuote(
    opts: ApiOptions,
    caseId: string,
    locale: Locale,
    brief?: string,
): Promise<{
    case: FactoryCaseDetail;
    draft_md: string;
    matches: QuoteMatchRow[];
    note_en: string | null;
    note_ja: string | null;
}> {
    const res = await apiFetch(`/agent/factory/cases/${encodeURIComponent(caseId)}/quote/draft`, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ locale, brief }),
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as {
        case: FactoryCaseDetail;
        draft_md: string;
        matches: QuoteMatchRow[];
        note_en: string | null;
        note_ja: string | null;
    };
    if (!res.ok) throw body;
    return body;
}

export async function listDrawingThreads(
    opts: ApiOptions,
    limit = 20,
): Promise<{ threads: DrawingThreadRow[] }> {
    const res = await apiFetch(`/agent/drawings/threads?limit=${limit}`, {
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
        },
    });
    if (res.status === 401) notifyUnauthorized();
    const body = (await res.json()) as { threads: DrawingThreadRow[] };
    if (!res.ok) throw body;
    return body;
}

/** FACTORY — poll until job reaches a terminal state. */
export async function fetchFactoryJob(opts: ApiOptions, jobId: string): Promise<FactoryJob> {
    const res = await factoryFetch(opts, `/jobs/${jobId}`);
    const body = await readFactoryJson<FactoryJob>(res);
    if (!res.ok) throw body;
    return body;
}

export async function selectFactoryJobPart(
    opts: ApiOptions,
    jobId: string,
    partId: string,
    callbacks?: FactoryJobPollCallbacks,
): Promise<FactoryJob> {
    const res = await factoryFetch(opts, `/jobs/${encodeURIComponent(jobId)}/select-part`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ part_id: partId }),
    });
    const body = await readFactoryJson<FactoryJob>(res);
    if (res.status === 202 && body.id) return waitForFactoryJob(opts, body.id, callbacks);
    if (!res.ok) throw body;
    return body;
}

export async function splitFactoryJobParts(
    opts: ApiOptions,
    jobId: string,
): Promise<{ parent_job_id: string; jobs: FactoryJob[] }> {
    const res = await factoryFetch(opts, `/jobs/${encodeURIComponent(jobId)}/split`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
    });
    const body = await readFactoryJson<{ parent_job_id: string; jobs: FactoryJob[] }>(res);
    if (!res.ok) throw body;
    return body;
}

const FACTORY_TERMINAL = new Set(["ready", "failed", "needs_clarify"]);

export type FactoryJobPollCallbacks = {
    onAccepted?: (job: FactoryJob) => void;
    onProgress?: (job: FactoryJob, elapsedMs: number) => void;
};

/** Poll until terminal status — reports stage on each tick (for live progress UI). */
export async function waitForFactoryJob(
    opts: ApiOptions,
    jobId: string,
    callbacks?: FactoryJobPollCallbacks,
): Promise<FactoryJob> {
    const started = Date.now();
    const deadline = started + 1_800_000;
    let first = true;
    let transientFailures = 0;
    while (Date.now() < deadline) {
        let job: FactoryJob;
        try {
            job = await fetchFactoryJob(opts, jobId);
            transientFailures = 0;
        } catch (err) {
            if (isTransientFactoryNetworkError(err) && transientFailures < 8) {
                transientFailures += 1;
                await new Promise((r) => setTimeout(r, Math.min(10_000, 2_000 * transientFailures)));
                continue;
            }
            if (isTransientFactoryNetworkError(err)) {
                throw new Error("factory_service_unavailable");
            }
            throw err;
        }
        const elapsedMs = Date.now() - started;
        if (first) {
            first = false;
            callbacks?.onAccepted?.(job);
        }
        callbacks?.onProgress?.(job, elapsedMs);
        if (FACTORY_TERMINAL.has(job.status)) {
            // Return terminal jobs to the caller — including failed/clarify —
            // so Sketch can show Review instead of a bogus "Upload failed".
            return job;
        }
        await new Promise((r) => setTimeout(r, 2000));
    }
    // Timed out while polling — try one last read before giving up.
    try {
        const last = await fetchFactoryJob(opts, jobId);
        if (FACTORY_TERMINAL.has(last.status)) return last;
    } catch {
        /* fall through */
    }
    throw new Error("factory job timed out");
}

async function pollFactoryJob(opts: ApiOptions, jobId: string, callbacks?: FactoryJobPollCallbacks): Promise<FactoryJob> {
    return waitForFactoryJob(opts, jobId, callbacks);
}

/** FACTORY — hybrid OCR + vision sketch → OpenSCAD job (direct API, long renders). */
export async function createFactoryJob(
    opts: ApiOptions,
    file: File,
    callbacks?: FactoryJobPollCallbacks,
): Promise<FactoryJob> {
    const q = new URLSearchParams({ filename: file.name });
    const res = await factoryFetch(opts, `/jobs?${q}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
    });
    const body = await readFactoryJson<FactoryJob>(res);
    if (res.status === 202 && body.id) {
        callbacks?.onAccepted?.(body);
        return pollFactoryJob(opts, body.id, callbacks);
    }
    if (!res.ok) throw body;
    return body;
}

/** FACTORY — run sketch pipeline on a file already in the Factory Files library. */
export async function createFactoryJobFromFile(
    opts: ApiOptions,
    fileId: string,
    filename: string,
): Promise<FactoryJob> {
    const blob = await getFileContent(opts, fileId);
    if (!blob) throw new Error("file_not_found");
    const type =
        blob.type ||
        (filename.toLowerCase().endsWith(".pdf") ? "application/pdf" : "application/octet-stream");
    const file = new File([blob], filename, { type });
    return createFactoryJob(opts, file);
}

export async function listFactorySamples(opts: ApiOptions): Promise<FactorySampleCatalog> {
    const res = await factoryFetch(opts, "/samples");
    const body = await readFactoryJson<FactorySampleCatalog>(res);
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactorySampleImage(opts: ApiOptions, sampleId: string): Promise<Blob> {
    const res = await factoryFetch(opts, `/samples/${encodeURIComponent(sampleId)}/image`);
    if (!res.ok) throw new Error(`factory sample image ${res.status}`);
    return res.blob();
}

export async function createFactoryJobFromSample(
    opts: ApiOptions,
    sampleId: string,
    callbacks?: FactoryJobPollCallbacks,
): Promise<FactoryJob> {
    const res = await factoryFetch(opts, `/samples/${encodeURIComponent(sampleId)}/job`, { method: "POST" });
    const body = await readFactoryJson<FactoryJob>(res);
    if (res.status === 202 && body.id) {
        callbacks?.onAccepted?.(body);
        return pollFactoryJob(opts, body.id, callbacks);
    }
    if (!res.ok) throw body;
    callbacks?.onAccepted?.(body);
    callbacks?.onProgress?.(body, 0);
    return body;
}

/** Operator clarify round-trip — update SketchIR on an existing job and re-render. */
export async function updateFactoryJobIr(
    opts: ApiOptions,
    jobId: string,
    ir: Record<string, unknown>,
): Promise<FactoryJob> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/ir`, {
        method: "PATCH",
        headers: {
            "Content-Type": "application/json",
            "X-Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify(ir),
    });
    const body = await readFactoryJson<FactoryJob>(res);
    if (res.status === 202 && body.id) return waitForFactoryJob(opts, body.id);
    if (!res.ok) throw body;
    return body;
}

// ── Customer corpus — the 69 raw AIテストデータ drawings, run through the real
//    pipeline (no golden IR, unlike /samples) ─────────────────────────────────

export type FactoryCorpusDrawing = {
    slug: string;
    drawing_id: string;
    tier: string;
    filename: string;
    pages: number;
};

export async function listFactoryCorpus(
    opts: ApiOptions,
): Promise<{ corpus: string; count: number; drawings: FactoryCorpusDrawing[] }> {
    const res = await factoryFetch(opts, "/corpus");
    const body = await readFactoryJson<{ corpus: string; count: number; drawings: FactoryCorpusDrawing[] }>(res);
    if (!res.ok) throw body;
    return body;
}

export async function createFactoryJobFromCorpus(
    opts: ApiOptions,
    slug: string,
    callbacks?: FactoryJobPollCallbacks,
): Promise<FactoryJob> {
    const res = await factoryFetch(opts, `/corpus/${slug}/job`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
    });
    const body = await readFactoryJson<FactoryJob>(res);
    if (res.status === 202 && body.id) {
        callbacks?.onAccepted?.(body);
        return waitForFactoryJob(opts, body.id, callbacks);
    }
    if (!res.ok) throw body;
    callbacks?.onAccepted?.(body);
    callbacks?.onProgress?.(body, 0);
    return body;
}

// ── HITL v2 validation layer (docs/planning/hitl-v2-design.md §6) ───────────

export type FactoryElementStatus = "proposed" | "verified" | "modified" | "rejected" | "deleted" | "added";

export type FactoryElement = {
    id: string;
    type: string;
    collection: "entities" | "features" | "dimensions" | "relationships" | "ops";
    status: FactoryElementStatus;
    source: string;
    confidence: number;
    page?: number | null;
    /** bbox [x0,y0,x1,y1], page-normalized 0..1, when the detector reported one (else null). */
    location?: number[] | null;
    /** ids of dimensions bound to this feature (EngineeringIR v2 links). */
    linked_dimensions?: string[];
    /** OCR snippets supporting this feature (EngineeringIR v2 links). */
    linked_ocr?: string[];
    reasoning?: string | null;
    created_by?: string;
    modified_by?: string | null;
    history: Array<{ ts: string; actor: string; action: string; value?: Record<string, unknown> | null }>;
};

/** Loose backing SketchIR feature (envelope.sketch_ir.features[i]) — `params`
 *  carries the semantic manufacturing detail (cbore_dia/cbore_depth, chamfer
 *  distance/angle, thread spec/pitch/depth, slot length/width, …). */
export type FactorySketchFeature = {
    kind?: string;
    id?: string;
    feature_type?: string;
    center?: number[];
    params?: Record<string, unknown>;
    bbox?: number[] | null;
    confidence?: number;
    status?: string;
    linked_dimensions?: string[];
    linked_ocr?: string[];
    [key: string]: unknown;
};

/** EngineeringIR v2 document / manufacturing block (all keys optional). */
export type FactoryDocument = {
    material?: string | null;
    thickness_mm?: number | string | null;
    part_name?: string | null;
    part_number?: string | null;
    drawing_number?: string | null;
    revision?: string | null;
    quantity?: number | string | null;
    surface_finish?: string | null;
    tolerance?: string | null;
    heat_treatment?: string | null;
    thread_specs?: string[];
    gdt?: string[];
    general_notes?: string[];
    notes?: string | null;
    ocr_text?: string | null;
    ocr_lane?: string | null;
    [key: string]: unknown;
};

export type FactoryEngineeringIr = {
    schema: string;
    created_at: string;
    created_by: string;
    sketch_ir: Record<string, unknown>;
    elements: Record<string, FactoryElement>;
    document: FactoryDocument;
    validation: {
        state: "extracted" | "in_review" | "validated";
        validated_by?: string | null;
        validated_at?: string | null;
        counts: Record<string, number>;
    };
};

export type FactoryElementActionResult = {
    element: FactoryElement;
    validation: FactoryEngineeringIr["validation"];
};

export async function fetchFactoryEngineeringIr(opts: ApiOptions, jobId: string): Promise<FactoryEngineeringIr> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/engineering-ir`);
    const body = await readFactoryJson<FactoryEngineeringIr>(res);
    if (!res.ok) throw body;
    return body;
}

/* ── Engineering Trace (ADR-0007) ─────────────────────────────────────────────
 * Stage-attributable observability. Read-only: the trace never feeds a gate. */

export type FactoryTraceStatus = "pass" | "degraded" | "fail" | "skipped" | "blocked";

export type FactoryTraceDelta = {
    added: Array<{ key: string; collection: string; id: string; type: string }>;
    removed: Array<{ key: string; collection: string; id: string; type: string }>;
    modified: Array<{ key: string; path: string; before: unknown; after: unknown }>;
    counts_before: Record<string, number>;
    counts_after: Record<string, number>;
};

export type FactoryTraceStage = {
    stage: string;
    attempt: number;
    status: FactoryTraceStatus;
    actor: string;
    started_at: string;
    ended_at: string | null;
    duration_ms: number;
    input: { refs: string[]; summary: Record<string, unknown> };
    output: { refs: string[]; summary: Record<string, unknown> };
    understanding: Record<string, unknown>;
    confidence: number | null;
    /** How the confidence was derived. Never empty when confidence is set. */
    confidence_basis: string;
    reasoning: Array<{ kind: string; text_en: string; text_ja: string }>;
    assumptions: Array<{
        code: string; statement_en: string; statement_ja: string;
        basis: string; impact: string; reversible: boolean;
    }>;
    uncertainties: Array<{
        code: string; statement_en: string; statement_ja: string;
        affected: string[]; resolution: string;
    }>;
    warnings: Array<{ code: string; severity: string; message_en: string; message_ja: string }>;
    ir_delta: FactoryTraceDelta | null;
    ir_version_before: number | null;
    ir_version_after: number | null;
    evidence: Array<{ kind: string; page: number | null; bbox: number[] | null; text: string; ref: string }>;
    model: {
        backend: string; model_id: string; url: string; prompt_version: string;
        tokens_in: number | null; tokens_out: number | null; latency_ms: number | null;
    } | null;
    next_action: string;
    error: string | null;
};

export type FactoryTraceLadderRow = {
    stage: string;
    name_en: string;
    name_ja: string;
    status: FactoryTraceStatus;
    attempt: number;
    attempts: number;
    confidence: number | null;
    confidence_basis: string;
    duration_ms: number;
    delta: string | null;
    ir_version_after: number | null;
    warnings: string[];
};

/** Why a stage went wrong. Only `engineering` findings can be a root cause —
 *  a downed sidecar is reported, never blamed. */
export type FactoryTraceFaultClass = "engineering" | "infrastructure" | "cascade";

export type FactoryTraceFinding = {
    stage: string;
    question: string;
    code: string;
    severity: string;
    verdict: "CONFIRMED" | "PLAUSIBLE";
    fault_class: FactoryTraceFaultClass;
    statement_en: string;
    statement_ja: string;
    evidence: Array<{ kind: string; page: number | null; bbox: number[] | null; text: string; ref: string }>;
    confidence: number | null;
};

export type FactoryTraceReport = {
    stage_verdicts: Record<string, FactoryTraceStatus>;
    findings: FactoryTraceFinding[];
    earliest_root_cause: string | null;
    root_cause_finding: FactoryTraceFinding | null;
    /** Set when a dependency outage stopped the run before any engineering
     *  judgement could be made fairly. Mutually exclusive with a root cause. */
    blocked_by_infrastructure: string | null;
    infrastructure_faults: FactoryTraceFinding[];
    overall_en: string;
    overall_ja: string;
    recommended_action: {
        stage: string | null; action: string; rationale_en: string; rationale_ja: string;
    };
    reviewed_at: string;
};

export type FactoryTrace = {
    schema_version: string;
    trace_id: string;
    job_id: string;
    pipeline_sha: string | null;
    input_fingerprint: string;
    started_at: string;
    ended_at: string | null;
    stages: FactoryTraceStage[];
    ir_versions: Array<{
        version: number; stage: string; attempt: number; sha256: string; path: string; created_at: string;
    }>;
    report: FactoryTraceReport | null;
    ladder: FactoryTraceLadderRow[];
    total_duration_ms: number;
};

export type FactoryTraceIrVersion = {
    version: number;
    stage: string;
    attempt: number;
    sha256: string;
    created_at: string;
    ir: Record<string, unknown>;
    delta: FactoryTraceDelta | null;
};

export type FactoryTraceRerunPlan = {
    job_id: string;
    stage: string;
    plan: { rerun: string[]; replayed: string[]; skipped: string[] };
    requires: string[];
    produces: string[];
    uses_model: boolean;
    fused_with: string[];
    estimated_saved_ms: number;
};

export async function fetchFactoryTrace(
    opts: ApiOptions,
    jobId: string,
    verbosity: "summary" | "full" = "summary",
): Promise<FactoryTrace> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/trace?verbosity=${verbosity}`);
    const body = await readFactoryJson<FactoryTrace>(res);
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactoryTraceReport(
    opts: ApiOptions,
    jobId: string,
    refresh = false,
): Promise<{ job_id: string; report: FactoryTraceReport; ladder: FactoryTraceLadderRow[] }> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/trace/report${refresh ? "?refresh=1" : ""}`);
    const body = await readFactoryJson<{
        job_id: string; report: FactoryTraceReport; ladder: FactoryTraceLadderRow[];
    }>(res);
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactoryTraceIrVersion(
    opts: ApiOptions,
    jobId: string,
    version: number,
): Promise<FactoryTraceIrVersion> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/trace/ir/${version}`);
    const body = await readFactoryJson<FactoryTraceIrVersion>(res);
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactoryTraceRerunPlan(
    opts: ApiOptions,
    jobId: string,
    stage: string,
): Promise<FactoryTraceRerunPlan> {
    const res = await factoryFetch(
        opts,
        `/jobs/${jobId}/trace/rerun-plan?stage=${encodeURIComponent(stage)}`,
    );
    const body = await readFactoryJson<FactoryTraceRerunPlan>(res);
    if (!res.ok) throw body;
    return body;
}

export async function patchFactoryElement(
    opts: ApiOptions,
    jobId: string,
    elementId: string,
    action: "verify" | "modify" | "reject" | "delete",
    value?: Record<string, unknown>,
    actor = "operator",
): Promise<FactoryElementActionResult> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/elements/${encodeURIComponent(elementId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, value, actor }),
    });
    const body = await readFactoryJson<FactoryElementActionResult>(res);
    if (!res.ok) throw body;
    return body;
}

export async function addFactoryElement(
    opts: ApiOptions,
    jobId: string,
    collection: FactoryElement["collection"],
    item: Record<string, unknown>,
    actor = "operator",
): Promise<{ element_id: string; element: FactoryElement; validation: FactoryEngineeringIr["validation"] }> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/elements`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ collection, item, actor }),
    });
    const body = await readFactoryJson<{ element_id: string; element: FactoryElement; validation: FactoryEngineeringIr["validation"] }>(res);
    if (!res.ok) throw body;
    return body;
}

export async function validateFactoryJob(
    opts: ApiOptions,
    jobId: string,
    actor = "operator",
): Promise<{ validation: FactoryEngineeringIr["validation"] }> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/validate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actor }),
    });
    const body = await readFactoryJson<{ validation: FactoryEngineeringIr["validation"] }>(res);
    if (!res.ok) throw body;
    return body;
}

export async function fetchFactoryAudit(
    opts: ApiOptions,
    jobId: string,
): Promise<{ job_id: string; events: Array<Record<string, unknown>> }> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/audit`);
    const body = await readFactoryJson<{ job_id: string; events: Array<Record<string, unknown>> }>(res);
    if (!res.ok) throw body;
    return body;
}

/** Sketch copilot — natural-language dimension edit with source vs addition provenance. */
export async function instructFactoryJob(
    opts: ApiOptions,
    jobId: string,
    instruction: string,
    confirm = false,
): Promise<FactoryInstructResult | FactoryJob> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/instruct`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify({ instruction, locale: opts.locale ?? "en", confirm }),
    });
    const body = await readFactoryJson<FactoryInstructResult | FactoryJob>(res);
    if (res.status === 409 && "status" in body && body.status === "confirm_required") {
        return body as FactoryInstructResult;
    }
    if (res.status === 202 && "id" in body && typeof body.id === "string") {
        return waitForFactoryJob(opts, body.id);
    }
    if (!res.ok) throw body;
    return body as FactoryJob;
}

export async function fetchFactoryJobSource(opts: ApiOptions, jobId: string): Promise<Blob> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/source`);
    if (!res.ok) throw new Error("source_not_found");
    return res.blob();
}

export function factoryPreviewUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/preview`;
}

export function factoryMeshUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/mesh`;
}

export function factoryStlUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/stl`;
}

export function factoryStepUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/step`;
}

export function factoryDxfUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/dxf`;
}

export function factoryCadqueryUrl(_opts: ApiOptions, jobId: string): string {
    return `${agentApiBase()}/agent/factory/jobs/${jobId}/cadquery`;
}

export async function fetchFactoryScad(opts: ApiOptions, jobId: string): Promise<string> {
    const res = await factoryFetch(opts, `/jobs/${jobId}/scad`);
    if (!res.ok) throw new Error(`factory scad ${res.status}`);
    return res.text();
}

/** Push-to-talk dictation — synchronous ASR for composer voice input (P9·1). */
export async function transcribeAudio(
    opts: ApiOptions,
    audio: Blob,
    filename = "dictation.webm",
): Promise<{ text: string; language: string }> {
    const q = new URLSearchParams({ filename });
    const res = await apiFetch(`/agent/transcribe?${q}`, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": "application/octet-stream",
        },
        body: audio,
        signal: opts.signal,
    });
    if (!res.ok) {
        const detail = await res.text();
        throw new Error(`transcribe ${res.status}: ${detail.slice(0, 160)}`);
    }
    return (await res.json()) as { text: string; language: string };
}

export interface BrainSearchResult {
    chunk_id: string;
    document_id: string;
    title: string;
    chunk_index: number;
    content: string;
    page_start: number;
    page_end: number;
    evidence_type: "chunk" | "table";
    bbox: [number, number, number, number] | null;
    score: number;
    /** What the hit is (Core labels every hit): a mail thread, a mail attachment, a meeting transcript or a document. */
    source_kind?: "email" | "email_attachment" | "meeting_transcript" | "document";
}

/** A Brain search the server did not answer; `status` 503 means the knowledge base is not reachable. */
export class BrainSearchError extends Error {
    constructor(readonly status: number) {
        super(`brainSearch ${status}`);
    }
}

export async function omnisearch(
    opts: ApiOptions,
    query: string,
    signal?: AbortSignal,
): Promise<OmnisearchResponse> {
    const q = new URLSearchParams({ q: query, limit: "5" });
    const res = await apiFetch(`/agent/search?${q}`, {
        headers: headers(opts),
        cache: "no-store",
        signal,
    });
    if (!res.ok) throw new Error(`omnisearch ${res.status}`);
    return (await res.json()) as OmnisearchResponse;
}

export interface OmnisearchChatHit {
    chat_id: string;
    title: string;
    snippet: string;
    updated_at?: string;
}

export interface OmnisearchFileHit {
    file_id: string;
    name: string;
    kind: string;
}

export interface OmnisearchEmailHit {
    message_id: string;
    thread_id: string;
    from_addr: string;
    snippet: string;
    sent_at?: string;
}

export interface OmnisearchCalendarHit {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at?: string;
}

export interface OmnisearchResponse {
    query: string;
    chats: OmnisearchChatHit[];
    files: OmnisearchFileHit[];
    knowledge: BrainSearchResult[];
    email: OmnisearchEmailHit[];
    calendar: OmnisearchCalendarHit[];
}

export async function brainSearch(opts: ApiOptions, query: string): Promise<BrainSearchResult[]> {
    const res = await apiFetch("/agent/brain/search", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ query }),
    });
    if (!res.ok) throw new BrainSearchError(res.status);
    const data = (await res.json()) as { results?: BrainSearchResult[] };
    return data.results ?? [];
}

/** A durable semantic-memory fact (memory v2 / M-A) for the "what I remember" panel. */
export interface MemoryFact {
    fact_id: string;
    content: string;
    source_ref: string;
    first_seen: string;
    last_seen: string;
    last_used: string;
}

/** List what the assistant durably remembers about this (tenant × product). */
export async function listMemoryFacts(opts: ApiOptions): Promise<MemoryFact[]> {
    const res = await apiFetch("/agent/brain/memory", { headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`listMemoryFacts ${res.status}`);
    const data = (await res.json()) as { facts: MemoryFact[] };
    return data.facts;
}


export async function getSuggestions(
    opts: ApiOptions,
    chatId: string,
): Promise<AssistantSuggestion[]> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/suggest`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ locale: opts.locale === "ja" ? "ja" : "en" }),
    });
    if (!res.ok) return [];
    const data = (await res.json()) as { suggestions?: unknown };
    return normalizeSuggestions(data.suggestions);
}


export async function generateMeetingMinutes(
    opts: ApiOptions,
    meetingId: string,
    title: string,
    locale: "ja" | "en",
    extras?: { template?: string; notes?: string },
): Promise<{ minutes_md: string; meeting_id: string; draft_id: string | null; draft_error: string | null }> {
    // In the body, not the URL: a page of notes overran the server's header limit (431).
    const body: Record<string, string> = { title, locale };
    if (extras?.template) body.template = extras.template;
    if (extras?.notes) body.notes = extras.notes.slice(0, 4000);
    const res = await apiFetch(
        `/agent/meetings/${encodeURIComponent(meetingId)}/minutes/generate`,
        { method: "POST", headers: headers(opts), body: JSON.stringify(body) },
    );
    if (!res.ok) throw new Error(`generateMeetingMinutes ${res.status}`);
    // `draft_id`: the approval draft the server minted for exactly these minutes (null when it could not, and then
    // `draft_error` says why: "minutes_too_long", or "mint_failed").
    const out = (await res.json()) as {
        minutes_md: string;
        meeting_id: string;
        draft_id?: string | null;
        draft_error?: string | null;
    };
    return {
        minutes_md: out.minutes_md,
        meeting_id: out.meeting_id,
        draft_id: out.draft_id ?? null,
        draft_error: out.draft_error ?? null,
    };
}

/** A meeting's whole transcript (the files row only keeps the first segments, for a fast list). */
export async function getMeetingTranscript(
    opts: ApiOptions,
    meetingId: string,
): Promise<{ segments: { start: number; end: number; speaker: string; text: string }[] }> {
    const res = await apiFetch(`/agent/meetings/${encodeURIComponent(meetingId)}/transcript`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`getMeetingTranscript ${res.status}`);
    const out = (await res.json()) as { segments?: { start: number; end: number; speaker: string; text: string }[] };
    return { segments: Array.isArray(out.segments) ? out.segments : [] };
}

export async function patchMeetingSpeakers(
    opts: ApiOptions,
    meetingId: string,
    overrides: Record<string, string>,
): Promise<{ meeting_id: string; speaker_overrides: Record<string, { display_name: string | null }> }> {
    const res = await apiFetch(`/agent/meetings/${encodeURIComponent(meetingId)}/speakers`, {
        method: "PATCH",
        headers: headers(opts),
        body: JSON.stringify({ overrides }),
    });
    if (!res.ok) throw new Error(`patchMeetingSpeakers ${res.status}`);
    return (await res.json()) as {
        meeting_id: string;
        speaker_overrides: Record<string, { display_name: string | null }>;
    };
}

export async function uploadMeetingAudio(
    opts: ApiOptions,
    meetingId: string,
    audio: Blob,
    filename: string,
    language?: "ja" | "en",
): Promise<FileRow> {
    const q = new URLSearchParams({ filename });
    if (language) q.set("lang", language);
    const path = `/agent/meetings/${encodeURIComponent(meetingId)}/audio?${q}`;
    // Large desktop recordings bypass the Next.js rewrite (size limits) — POST direct to API (CORS allow-listed).
    const url = `${agentApiBase()}${path}`;
    const res = await fetch(url, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${opts.token}`,
            [PRODUCT_HEADER]: opts.product,
            "Content-Type": audio.type || "application/octet-stream",
        },
        body: audio,
    });
    if (!res.ok) {
        let detail = `upload failed (${res.status})`;
        try {
            const body = (await res.json()) as { message?: string; error?: string };
            detail = body.message || body.error || detail;
        } catch {
            /* non-json body */
        }
        throw new Error(detail);
    }
    const body = (await res.json()) as { recording?: FileRow };
    if (!body.recording?.file_id) {
        throw new Error("upload failed (missing recording row)");
    }
    return body.recording;
}

export async function listApprovals(opts: ApiOptions, status = "pending"): Promise<ApprovalRow[]> {
    const res = await apiFetch(`/agent/approvals?status=${encodeURIComponent(status)}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`listApprovals ${res.status}`);
    const data = (await res.json()) as { approvals: ApprovalRow[] };
    return data.approvals;
}

export async function approveDraft(opts: ApiOptions, draftId: string): Promise<void> {
    const res = await apiFetch("/agent/approve", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ draft_id: draftId }),
    });
    if (!res.ok) {
        const body = await res.text();
        throw new Error(`approve ${res.status}: ${body}`);
    }
}

export async function rejectDraft(opts: ApiOptions, draftId: string): Promise<void> {
    const res = await apiFetch("/agent/reject", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ draft_id: draftId }),
    });
    if (!res.ok) throw new Error(`reject ${res.status}`);
}

export type GradeCorrectionItem = {
    question_id: string;
    awarded: number;
    note?: string;
};

/** Teacher-edited awards → Core mints a NEW pending grading_commit (E-005).
 *  Does not land a grade; the teacher still seals. */
export async function correctGradingDraft(
    opts: ApiOptions,
    draftId: string,
    items: GradeCorrectionItem[],
): Promise<{ draft_id: string; superseded: string }> {
    const res = await apiFetch(`/agent/approvals/${encodeURIComponent(draftId)}/correct`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ items }),
    });
    if (!res.ok) {
        const body = await res.text();
        throw new Error(`correct ${res.status}: ${body}`);
    }
    return (await res.json()) as { draft_id: string; superseded: string };
}

export interface GoogleStatus {
    connected: boolean;
    email?: string;
    connected_at?: string;
    /** The stored login no longer works (revoked, or a "Testing" Google app's 7-day token): reconnect. */
    login_expired?: boolean;
    /** Permissions added since this account connected (a reconnect grants them). */
    missing_scopes?: string[];
}

export async function getGoogleStatus(opts: ApiOptions): Promise<GoogleStatus> {
    const res = await apiFetch("/agent/oauth/google/status", {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`googleStatus ${res.status}`);
    return (await res.json()) as GoogleStatus;
}

export interface GoogleOAuthSetupHint {
    redirect_uri: string | null;
    redirect_uri_alternate: string;
    redirect_uris_recommended: string[];
    javascript_origin: string;
    client_id_prefix: string | null;
    configured: boolean;
}

export async function getGoogleOAuthSetupHint(
    opts: ApiOptions,
): Promise<GoogleOAuthSetupHint> {
    const res = await apiFetch("/agent/oauth/google/setup-hint", {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`googleSetupHint ${res.status}`);
    return (await res.json()) as GoogleOAuthSetupHint;
}

export async function getGoogleOAuthStartUrl(opts: ApiOptions, returnTo?: string): Promise<string> {
    const q = new URLSearchParams();
    if (returnTo) q.set("return_to", returnTo);
    const suffix = q.toString() ? `?${q}` : "";
    const res = await apiFetch(`/agent/oauth/google/start${suffix}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) {
        let code: string | undefined;
        try {
            const body = (await res.json()) as { error?: string };
            code = body.error;
        } catch {
            /* ignore */
        }
        const err = new Error(`googleOAuthStart ${res.status}`) as Error & {
            status?: number;
            code?: string;
        };
        err.status = res.status;
        err.code = code;
        throw err;
    }
    const data = (await res.json()) as { url: string };
    return data.url;
}

/**
 * Finish a Google sign-in that came back from consent (`/{product}/oauth/google/complete?code=…`). The server lands it only
 * when the person signed in here started it. Always resolves with where to go next: `ok` false carries the reason code.
 */
export async function completeGoogleOAuth(
    opts: ApiOptions,
    code: string,
): Promise<{ ok: boolean; reason?: string; returnTo?: string }> {
    const res = await apiFetch("/agent/oauth/google/complete", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ code }),
        cache: "no-store",
    });
    const data = (await res.json().catch(() => ({}))) as { error?: string; return_to?: string };
    return res.ok
        ? { ok: true, returnTo: data.return_to }
        : { ok: false, reason: data.error ?? `http_${res.status}`, returnTo: data.return_to };
}

export async function disconnectGoogle(opts: ApiOptions): Promise<void> {
    const res = await apiFetch("/agent/oauth/google", {
        method: "DELETE",
        headers: headers(opts),
    });
    if (!res.ok) throw new Error(`googleDisconnect ${res.status}`);
}

// ── IMAP / SMTP (on-prem mail) ──────────────────────────────────────────────

export interface ImapStatus {
    connected: boolean;
    address?: string;
    imap_host?: string;
    imap_port?: number;
    smtp_host?: string;
    smtp_port?: number;
    connected_at?: string;
}

export interface ImapConnectInput {
    address: string;
    password: string;
    username?: string;
    imapHost?: string;
    imapPort?: number;
    imapSecurity?: "tls" | "starttls" | "plain";
    smtpHost?: string;
    smtpPort?: number;
    smtpSecurity?: "tls" | "starttls" | "plain";
}

export async function getImapStatus(opts: ApiOptions): Promise<ImapStatus> {
    const res = await apiFetch("/agent/imap/status", {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`imapStatus ${res.status}`);
    return (await res.json()) as ImapStatus;
}

export async function connectImap(
    opts: ApiOptions,
    input: ImapConnectInput,
): Promise<{ connected: boolean; address: string; synced: number }> {
    const res = await apiFetch("/agent/imap/connect", {
        method: "POST",
        headers: { ...headers(opts), "Content-Type": "application/json" },
        body: JSON.stringify(input),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    if (!res.ok) {
        const err = new Error(
            (data.message as string) || (data.error as string) || `imapConnect ${res.status}`,
        ) as Error & { reason?: string };
        // Why the server could not be reached (auth_failed, tls_failed, …) — the panel words it in the UI language.
        if (typeof data.reason === "string") err.reason = data.reason;
        throw err;
    }
    return data as { connected: boolean; address: string; synced: number };
}

export async function disconnectImap(opts: ApiOptions): Promise<void> {
    const res = await apiFetch("/agent/imap", {
        method: "DELETE",
        headers: headers(opts),
    });
    if (!res.ok) throw new Error(`imapDisconnect ${res.status}`);
}

export interface InboxThreadSummary {
    thread_id: string;
    subject: string;
    from: string;
    snippet: string;
    date: string;
    unread: boolean;
    /** Gmail label ids on the thread (E2) — resolve to names via listInboxLabels(). */
    label_ids?: string[];
    /** AI triage data (E3) — present when the local cache has been populated. */
    triage?: {
        urgency: "urgent" | "normal" | "low";
        summary?: string;
        is_spam?: boolean;
        suggested_reply?: string;
        /** 2-3 short action chip labels for the reader pane. */
        suggested_actions?: string[];
    };
    /** Deterministic smart-inbox buckets (E4) — always present on synced threads. */
    smart?: SmartThreadInfo;
}

/** A mailbox label the user owns (Finance/Product/Ops/…). System labels are not returned. */
export interface GmailLabel {
    id: string;
    name: string;
    type: "user";
    color?: { background?: string; text?: string };
}

export interface InboxAttachment {
    attachment_id: string;
    filename: string;
    mime_type: string;
    size: number;
}

export interface InboxMessage {
    message_id: string;
    from: string;
    to: string;
    subject: string;
    date: string;
    body_text: string;
    /** Present when the original email had a rich text/html part. */
    body_html?: string;
    attachments?: InboxAttachment[];
}

export interface InboxThreadOverview {
    message_id: string;
    bullets: string[];
    urgency: "urgent" | "normal" | "low";
    is_spam: boolean;
    locale?: "en" | "ja";
    /** Short reply suggestion from fast-lane triage (optional). */
    suggested_reply?: string;
    /** 2-3 short action chip labels for the reader pane (optional). */
    suggested_actions?: string[];
}

function inboxLocaleQuery(opts: ApiOptions): string {
    const loc = opts.locale === "ja" ? "ja" : "en";
    return `locale=${encodeURIComponent(loc)}`;
}

export interface InboxThreadDetail {
    thread_id: string;
    subject: string;
    messages: InboxMessage[];
    overview?: InboxThreadOverview;
}

export class RateLimitedError extends Error {}

export type EmailFolderId = "inbox" | "sent" | "drafts" | "trash";

export async function listInboxThreads(
    opts: ApiOptions,
    limit = 15,
    folder: EmailFolderId = "inbox",
    /** Optional Gmail user-label id filter (E2). */
    label?: string,
): Promise<InboxThreadSummary[]> {
    return (await listInboxPage(opts, { limit, folder, label })).threads;
}

/** One page of the inbox (newest first) and how many threads the whole inbox holds — the "1–50 of 652" of the pager. */
export async function listInboxPage(
    opts: ApiOptions,
    page: { limit: number; offset?: number; folder?: EmailFolderId; label?: string },
): Promise<{ threads: InboxThreadSummary[]; total: number }> {
    const q = new URLSearchParams({ limit: String(page.limit), folder: page.folder ?? "inbox" });
    if (page.offset) q.set("offset", String(page.offset));
    if (page.label) q.set("label", page.label);
    const res = await apiFetch(
        `/agent/inbox/threads?${q.toString()}&${inboxLocaleQuery(opts)}`,
        {
        headers: headers(opts),
        cache: "no-store",
    },
    );
    if (res.status === 429) throw new RateLimitedError("gmail rate limited");
    if (res.status === 502) return { threads: [], total: 0 };
    if (!res.ok) throw new Error(`listInboxThreads ${res.status}`);
    const data = (await res.json()) as { threads: InboxThreadSummary[]; total?: number };
    // A live-Gmail answer (nothing synced yet) carries no total: the page itself is all there is.
    return { threads: data.threads, total: data.total ?? (page.offset ?? 0) + data.threads.length };
}

/* ── A1/A2 connectors + Today's Briefing ─────────────────────────────────────
   The ONE abstraction Assistant / Home / Brain consume. None of them talk to
   Gmail/Calendar/GitHub directly — connector-specific logic stays in the BE
   connector layer, so a new connector needs no change here. */
export type ConnectorId = "gmail" | "google_calendar" | "github";
export type SyncState = "never" | "idle" | "syncing" | "error";

/** Credential-free by construction: an account LABEL + scope names only. */
export interface ConnectorStatus {
    id: ConnectorId;
    name: string;
    connected: boolean;
    account: string | null;
    permissions: string[];
    capabilities: string[];
    /** The account is stored but its login no longer works (revoked or expired): only reconnecting fixes it. */
    needs_reconnect?: boolean;
    sync: { state: SyncState; last_sync: string | null; detail?: string };
}

export type BriefingSignalKind =
    | "email_needs_reply"
    | "email_waiting_on"
    | "meeting_today"
    | "pr_review_requested"
    | "issue_assigned";

/** A deterministic briefing line + the evidence that backs it. */
export interface BriefingItem {
    id: string;
    kind: BriefingSignalKind;
    text: { en: string; ja: string };
    sources: ConnectorId[];
    count: number;
    at?: string;
    evidence: { id: string; title: string; url?: string }[];
}

export interface Briefing {
    items: BriefingItem[];
    connectors: ConnectorStatus[];
    generated_at: string;
}

/** A2 — connector health. Fail-soft: [] never breaks a page. */
export async function listConnectors(opts: ApiOptions): Promise<ConnectorStatus[]> {
    const res = await apiFetch("/agent/connectors", { headers: headers(opts), cache: "no-store" });
    // A refusal is not "nothing connected": the caller says the status could not be checked.
    if (!res.ok) throw new Error(`listConnectors ${res.status}`);
    const data = (await res.json().catch(() => ({}))) as { connectors?: ConnectorStatus[] };
    return data.connectors ?? [];
}

/** A1 — Today's Briefing (deterministic, BE-cached). Fail-soft: null. */
export async function getBriefing(opts: ApiOptions): Promise<Briefing | null> {
    const res = await apiFetch("/agent/briefing", { headers: headers(opts), cache: "no-store" });
    if (!res.ok) return null;
    const data = (await res.json().catch(() => null)) as Briefing | null;
    return data && Array.isArray(data.items) ? data : null;
}

/** Link a GitHub PAT. The token is sent once over the authed channel and is
 *  never returned by any GET — the BE encrypts it at rest. */
export async function connectGithub(
    opts: ApiOptions,
    token: string,
    scopes?: string,
): Promise<{ connected: boolean; account: string }> {
    const res = await apiFetch("/agent/connectors/github", {
        method: "POST",
        headers: { ...headers(opts), "Content-Type": "application/json" },
        body: JSON.stringify({ token, ...(scopes ? { scopes } : {}) }),
    });
    const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
    if (!res.ok) throw new Error((data.error as string) || `connectGithub ${res.status}`);
    return data as { connected: boolean; account: string };
}

export async function disconnectGithub(opts: ApiOptions): Promise<void> {
    await apiFetch("/agent/connectors/github", { method: "DELETE", headers: headers(opts) });
}

/** E1 — deterministic inbox triage buckets. Only computable buckets are returned. */
export type TriageBucket = "needs_reply" | "waiting_on" | "fyi";
export interface InboxTriage {
    counts: Record<TriageBucket, number>;
    /** thread_id → bucket */
    threads: Record<string, TriageBucket>;
}

/** E1 — the triage chips + per-thread bucket. Fail-soft: null when unavailable. */
export async function getInboxTriage(
    opts: ApiOptions,
    limit = 50,
    folder: EmailFolderId = "inbox",
): Promise<InboxTriage | null> {
    const res = await apiFetch(
        `/agent/inbox/triage?limit=${limit}&folder=${encodeURIComponent(folder)}`,
        { headers: headers(opts), cache: "no-store" },
    );
    if (!res.ok) return null;
    const data = (await res.json().catch(() => null)) as InboxTriage | null;
    return data && data.counts ? data : null;
}

/** E2 — the mailbox's own labels, for the Email rail + per-thread tag chips. Fail-soft. */
export async function listInboxLabels(opts: ApiOptions): Promise<GmailLabel[]> {
    const res = await apiFetch("/agent/inbox/labels", {
        headers: headers(opts),
        cache: "no-store",
    });
    if (res.status === 429) throw new RateLimitedError("gmail rate limited");
    // Not connected / upstream down → no labels, never break the page.
    if (!res.ok) return [];
    const data = (await res.json().catch(() => ({}))) as { labels?: GmailLabel[] };
    return data.labels ?? [];
}

export async function getInboxThread(
    opts: ApiOptions,
    threadId: string,
): Promise<InboxThreadDetail> {
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}?${inboxLocaleQuery(opts)}`,
        {
        headers: headers(opts),
        cache: "no-store",
    },
    );
    if (!res.ok) throw new Error(`getInboxThread ${res.status}`);
    const data = (await res.json()) as { thread: InboxThreadDetail };
    return data.thread;
}

async function inboxThreadAction(
    opts: ApiOptions,
    threadId: string,
    action: "archive" | "trash" | "read" | "unread",
): Promise<void> {
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}/${action}`,
        { method: "POST", headers: headers(opts) },
    );
    if (res.status === 429) throw new RateLimitedError("gmail rate limited");
    if (!res.ok) {
        const data = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(data.error || `inbox ${action} ${res.status}`);
    }
}

export async function archiveInboxThread(opts: ApiOptions, threadId: string): Promise<void> {
    await inboxThreadAction(opts, threadId, "archive");
}

export async function trashInboxThread(opts: ApiOptions, threadId: string): Promise<void> {
    await inboxThreadAction(opts, threadId, "trash");
}

export async function markInboxThreadRead(opts: ApiOptions, threadId: string): Promise<void> {
    await inboxThreadAction(opts, threadId, "read");
}

export async function markInboxThreadUnread(opts: ApiOptions, threadId: string): Promise<void> {
    await inboxThreadAction(opts, threadId, "unread");
}

export async function summarizeInboxThread(
    opts: ApiOptions,
    threadId: string,
    force = false,
): Promise<InboxThreadOverview> {
    const q = new URLSearchParams({ locale: opts.locale === "ja" ? "ja" : "en" });
    if (force) q.set("force", "1");
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}/summarize?${q}`,
        { method: "POST", headers: headers(opts) },
    );
    if (res.status === 429) throw new RateLimitedError("gmail rate limited");
    if (!res.ok) {
        const data = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(data.error || `summarizeInboxThread ${res.status}`);
    }
    const data = (await res.json()) as { overview: InboxThreadOverview };
    return data.overview;
}

export interface BatchClassifyResult {
    thread_id: string;
    urgency: "urgent" | "normal" | "low";
    suggested_actions: string[];
    from_cache: boolean;
}

/**
 * E3 — batch AI classify: enriches thread list with urgency + suggested_actions.
 * Cache-first on BE (zero model calls for cached threads). Fail-soft: returns []
 * on any error so it never blocks inbox display.
 */
export async function batchClassifyThreads(
    opts: ApiOptions,
    threadIds: string[],
): Promise<BatchClassifyResult[]> {
    if (threadIds.length === 0) return [];
    const q = inboxLocaleQuery(opts);
    const res = await apiFetch(
        `/agent/inbox/threads/batch-classify?${q}`,
        {
            method: "POST",
            headers: { ...headers(opts), "Content-Type": "application/json" },
            body: JSON.stringify({ threads: threadIds.map((id) => ({ thread_id: id })) }),
            cache: "no-store",
        },
    ).catch(() => null);
    if (!res || !res.ok) return [];
    const data = (await res.json().catch(() => null)) as { results?: BatchClassifyResult[] } | null;
    return data?.results ?? [];
}

/* ── E4/E5: smart inbox — buckets, briefing, conversation summary ──────────── */

export type SmartBucket =
    | "needs_reply"
    | "waiting_on"
    | "urgent"
    | "approvals"
    | "finance"
    | "security"
    | "newsletters"
    | "team_updates"
    | "fyi";

export interface SmartFollowUp {
    thread_id: string;
    subject: string;
    counterpart: string;
    days_waiting: number;
    since: string;
}

/** Deterministic classification attached to every thread row (no model call). */
export interface SmartThreadInfo {
    buckets: SmartBucket[];
    primary: SmartBucket;
    /** Why each bucket fired — surfaced as the "why?" tooltip. */
    reasons: Partial<Record<SmartBucket, string>>;
    follow_up?: SmartFollowUp;
}

export interface BriefingLine {
    kind: "unread" | "needs_reply" | "urgent" | "approvals" | "meetings" | "waiting_on" | "follow_up";
    text: string;
    count: number;
    /** Evidence — the threads this line was counted from (one-click verification). */
    thread_ids: string[];
}

export interface InboxBriefing {
    generated_at: string;
    locale: "en" | "ja";
    scanned: number;
    unread: number;
    counts: Record<SmartBucket, number>;
    lines: BriefingLine[];
    follow_ups: SmartFollowUp[];
    grounded_on: {
        source: string;
        threads: number;
        ai_classified: number;
        mailbox: string;
    };
}

/**
 * E4 — the morning briefing. Deterministic on the BE (no model call), so this is
 * cheap enough to call on every mount. Fail-soft: null on any error, and the page
 * simply renders without the strip rather than breaking.
 */
export async function fetchInboxBriefing(opts: ApiOptions): Promise<InboxBriefing | null> {
    const res = await apiFetch(`/agent/inbox/briefing?${inboxLocaleQuery(opts)}`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as InboxBriefing | null;
}

/* ── A4: Inbox Health + AI Insights (both deterministic on the BE) ────────── */

export interface HealthMetric {
    key:
        | "blocking_others"
        | "overdue_replies"
        | "approvals"
        | "waiting_on_others"
        | "newsletters_hidden"
        | "avg_reply_hours";
    label: { en: string; ja: string };
    /** -1 on `avg_reply_hours` means "not enough data" — never render it as 0. */
    value: number;
    thread_ids: string[];
    negative: boolean;
}

export interface InboxHealth {
    generated_at: string;
    locale: "en" | "ja";
    scanned: number;
    score: number;
    metrics: HealthMetric[];
    grounded_on: { source: string; threads: number; mailbox: string };
}

export interface InboxInsight {
    kind: "topic" | "person" | "bulk";
    text: { en: string; ja: string };
    thread_ids: string[];
    anchor: string;
}

/** Measured, not guessed — safe on every render (no model, no Gmail quota). */
export async function fetchInboxHealth(opts: ApiOptions): Promise<InboxHealth | null> {
    const res = await apiFetch(`/agent/inbox/health?${inboxLocaleQuery(opts)}`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as InboxHealth | null;
}

/** Deterministic thematic grouping; each insight names its own threads. */
export async function fetchInboxInsights(opts: ApiOptions): Promise<InboxInsight[]> {
    const res = await apiFetch(`/agent/inbox/insights?${inboxLocaleQuery(opts)}`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return [];
    const data = (await res.json().catch(() => null)) as { insights?: InboxInsight[] } | null;
    return data?.insights ?? [];
}

/* ── A5: Related Context for one thread ───────────────────────────────────── */

export interface ContextPerson {
    address: string;
    name: string;
    messages: number;
    is_me: boolean;
}

export interface RelatedEvent {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    /** Which deterministic rule matched — shown so a surprising match can be judged. */
    matched_by: "attendee" | "subject";
    matched_on: string[];
}

export interface RelatedItem {
    connector: string;
    kind: string;
    id: string;
    title: string;
    url?: string;
    matched_by: "subject";
    matched_on: string[];
}

export interface Relationship {
    counterpart: string;
    name: string;
    emails: number;
    meetings: number;
    /** null = not enough data. Never render as 0. */
    median_reply_hours: number | null;
    last_contact: string | null;
}

export interface ThreadContext {
    thread_id: string;
    people: ContextPerson[];
    related_events: RelatedEvent[];
    related_items: RelatedItem[];
    relationship: Relationship | null;
    grounded_on: { source: string; threads_scanned: number; events_scanned: number };
}

/** Deterministic joins over synced stores — no model, no live connector call. */
export async function fetchThreadContext(
    opts: ApiOptions,
    threadId: string,
): Promise<ThreadContext | null> {
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}/context`,
        { headers: headers(opts), cache: "no-store" },
    ).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as ThreadContext | null;
}

export interface CitedClaim {
    text: string;
    /** Message ids proving the claim. Never empty — uncited claims are dropped BE-side. */
    evidence: string[];
    evidence_n: number[];
}

export interface ConversationSummary {
    thread_id: string;
    subject: string;
    locale: "en" | "ja";
    message_count: number;
    timeline: {
        n: number;
        message_id: string;
        from: string;
        is_me: boolean;
        sent_at: string;
        preview: string;
    }[];
    people: { address: string; messages: number; is_me: boolean }[];
    summary: string;
    decisions: CitedClaim[];
    pending_questions: CitedClaim[];
    next_action: (CitedClaim & { owner: string }) | null;
    grounded_on: {
        messages_analyzed: number;
        messages_total: number;
        truncated: boolean;
        /** Claims the model made that failed citation checks and were withheld. */
        dropped_uncited: number;
    };
}

/**
 * E5 — whole-thread summary (timeline · decisions · open questions · next action).
 * Triggers a model call, so it is deliberately on-demand rather than automatic.
 */
export async function fetchConversationSummary(
    opts: ApiOptions,
    threadId: string,
): Promise<ConversationSummary | null> {
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}/conversation-summary?${inboxLocaleQuery(opts)}`,
        { method: "POST", headers: headers(opts), cache: "no-store" },
    ).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as ConversationSummary | null;
}

/**
 * An AI reply draft grounded in the thread AND the Brain — the same knowledge the Assistant cites: files, email and
 * attachments, meeting transcripts (BE lib/google/replyDraft.ts). ADVISORY: the user edits it in the compose form,
 * and sending is still mint → approve.
 */
export interface ReplyDraft {
    thread_id: string;
    /** The newest message of the thread when the draft was written. */
    message_id: string;
    mode: "reply" | "follow_up";
    to: string;
    subject: string;
    /** The language of the email being answered — the draft follows it, not the UI. */
    language: "ja" | "en";
    /** The compose text: citation markers removed, placeholders kept. */
    body: string;
    /** The same text with its [n] markers. */
    body_cited: string;
    citations: AnswerCitation[];
    verifications: { ref: number; status: CitationVerification; trust_score?: number }[];
    /** Facts the email needs that nobody wrote down; each is a placeholder in `body`. */
    missing: string[];
    /** Figures found in neither the thread nor any retrieved source. */
    unverified_figures: string[];
    /** Firm promises (send, ship, deliver…) no source states and no placeholder marks as open. Older drafts lack it. */
    unsupported_commitments?: string[];
    grounded_on: {
        /** "withheld": drafted from the thread alone, the Brain not searched (a sender the user has not written to). */
        brain: "ok" | "no_match" | "unavailable" | "off" | "withheld";
        sources_retrieved: number;
        sources_cited: number;
        messages: number;
        invalid_refs: number;
    };
    generated_at: string;
    model: string;
    /** True when the draft was prepared earlier (in the background, or by an earlier request). */
    cached?: boolean;
}

/** The draft already prepared for the thread's newest message, or null. A store read — no model call. */
export async function fetchReplyDraft(opts: ApiOptions, threadId: string): Promise<ReplyDraft | null> {
    const res = await apiFetch(`/agent/inbox/threads/${encodeURIComponent(threadId)}/draft-reply`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    const data = (await res.json().catch(() => null)) as { draft?: ReplyDraft } | null;
    return data?.draft ?? null;
}

/** Write a reply draft now: one Brain search and one model call. `force` replaces a stored draft. */
export async function requestReplyDraft(
    opts: ApiOptions,
    threadId: string,
    force = false,
): Promise<ReplyDraft | null> {
    const res = await apiFetch(
        `/agent/inbox/threads/${encodeURIComponent(threadId)}/draft-reply${force ? "?force=1" : ""}`,
        { method: "POST", headers: headers(opts), cache: "no-store" },
    ).catch(() => null);
    if (!res || !res.ok) return null;
    const data = (await res.json().catch(() => null)) as { draft?: ReplyDraft } | null;
    return data?.draft ?? null;
}

/* ── A3: the unified Action layer ──────────────────────────────────────────
   ONE type, every surface. Home, Email, Brain and a future Task Center consume
   `Action` and nothing else — no page ever learns what a Gmail thread or a
   GitHub PR is. Adding a connector adds no field and changes no consumer. */

export type ActionType =
    | "reply"
    | "review"
    | "approve"
    | "schedule"
    | "attend"
    | "follow_up"
    | "complete_task"
    | "read";

export type ActionStatus = "suggested" | "accepted" | "scheduled" | "completed" | "dismissed";
export type ActionPriority = "urgent" | "high" | "normal" | "low";

export interface ActionEvidence {
    kind: string;
    ref: string;
    /** Verbatim span from the source — never a paraphrase. */
    quote?: string;
    url?: string;
}

export interface Action {
    id: string;
    title: string;
    description: string;
    action_type: ActionType;
    source: string;
    source_connector: ConnectorId;
    source_reference: { kind: string; id: string; url?: string };
    owner: string;
    assignee: string;
    priority: ActionPriority;
    /** null when the source stated no deadline. Never inferred. */
    deadline: string | null;
    created_at: string;
    updated_at: string;
    status: ActionStatus;
    confidence: number;
    /** Non-empty by BE contract — an Action without proof is never sent. */
    evidence: ActionEvidence[];
    /** One sentence naming the signal that produced this Action. */
    reasoning: string;
    suggested_by: "deterministic" | "llm";
    accepted_by: string | null;
    completed_at: string | null;
}

export interface ActionEventRow {
    event_id: number;
    action_id: string;
    at: string;
    from_status: string;
    to_status: string;
    actor: string;
    note: string;
}

export interface ActionExtractResult {
    actions: Action[];
    /** Connectors that failed — shown so an absence can be explained, not hidden. */
    failures: { connector: ConnectorId; detail: string }[];
    stats: {
        candidates: number;
        deterministic: number;
        llm: number;
        reasoning_calls: number;
        persisted: number;
    };
}

export interface ActionFilter {
    status?: ActionStatus[];
    connector?: ConnectorId;
    action_type?: ActionType;
    priority?: ActionPriority;
    q?: string;
    limit?: number;
}

/**
 * Read the shared Action store. Pure store read on the BE — no connector call
 * and no model call — so this is safe on every render.
 */
export async function listActions(opts: ApiOptions, filter: ActionFilter = {}): Promise<Action[]> {
    const p = new URLSearchParams();
    if (filter.status?.length) p.set("status", filter.status.join(","));
    if (filter.connector) p.set("connector", filter.connector);
    if (filter.action_type) p.set("action_type", filter.action_type);
    if (filter.priority) p.set("priority", filter.priority);
    if (filter.q) p.set("q", filter.q);
    p.set("limit", String(filter.limit ?? 100));
    const res = await apiFetch(`/agent/actions?${p.toString()}`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return [];
    const data = (await res.json().catch(() => null)) as { actions?: Action[] } | null;
    return data?.actions ?? [];
}

/**
 * Refresh from connectors. Explicit, never automatic on render: it touches
 * connectors and (only with `allowLlm` AND a compositional passage) inference.
 */
export async function refreshActions(
    opts: ApiOptions,
    allowLlm = false,
): Promise<ActionExtractResult | null> {
    const res = await apiFetch(`/agent/actions/extract${allowLlm ? "?llm=1" : ""}`, {
        method: "POST",
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as ActionExtractResult | null;
}

/**
 * Record a human decision. RECORDS INTENT ONLY — accepting "Approve the PO"
 * does not approve anything; real execution stays behind the approve-then-send
 * moat. Returns null on a rejected transition so the caller can stay calm.
 */
export async function setActionStatus(
    opts: ApiOptions,
    id: string,
    status: ActionStatus,
    note?: string,
): Promise<Action | null> {
    const res = await apiFetch(`/agent/actions/${encodeURIComponent(id)}/status`, {
        method: "POST",
        headers: { ...headers(opts), "Content-Type": "application/json" },
        body: JSON.stringify({ status, ...(note ? { note } : {}) }),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    const data = (await res.json().catch(() => null)) as { action?: Action } | null;
    return data?.action ?? null;
}

/** One Action plus its full lifecycle history — the audit view. */
export async function getActionDetail(
    opts: ApiOptions,
    id: string,
): Promise<{ action: Action; history: ActionEventRow[] } | null> {
    const res = await apiFetch(`/agent/actions/${encodeURIComponent(id)}`, {
        headers: headers(opts),
        cache: "no-store",
    }).catch(() => null);
    if (!res || !res.ok) return null;
    return (await res.json().catch(() => null)) as { action: Action; history: ActionEventRow[] } | null;
}

export function isGoogleMeetUrl(raw: string): boolean {
    try {
        const u = new URL(raw.trim());
        if (u.protocol !== "https:") return false;
        if (u.username || u.password) return false;
        const host = u.hostname.toLowerCase();
        return host === "meet.google.com" || host === "stream.meet.google.com";
    } catch {
        return false;
    }
}

export interface CalendarEventSummary {
    event_id: string;
    title: string;
    starts_at: string;
    ends_at: string;
    location: string;
    attendees: string[];
    description: string;
    status: string;
    meet_url: string;
}

function normalizeCalendarEvent(
    row: Partial<CalendarEventSummary> & { meta?: string },
): CalendarEventSummary {
    const startsAt =
        typeof row.starts_at === "string" && row.starts_at ? row.starts_at : new Date().toISOString();
    let attendees = Array.isArray(row.attendees)
        ? row.attendees.filter((v): v is string => typeof v === "string")
        : [];
    let description = typeof row.description === "string" ? row.description : "";
    let status = typeof row.status === "string" && row.status ? row.status : "confirmed";
    let meetUrl = typeof row.meet_url === "string" ? row.meet_url : "";

    if (typeof row.meta === "string" && row.meta) {
        try {
            const meta = JSON.parse(row.meta) as {
                attendees?: unknown;
                description?: string;
                status?: string;
                meet_url?: string;
            };
            if (Array.isArray(meta.attendees)) {
                attendees = meta.attendees.filter((v): v is string => typeof v === "string");
            }
            if (typeof meta.description === "string") description = meta.description;
            if (typeof meta.status === "string" && meta.status) status = meta.status;
            if (typeof meta.meet_url === "string") meetUrl = meta.meet_url;
        } catch {
            /* ignore malformed meta */
        }
    }

    return {
        event_id: typeof row.event_id === "string" && row.event_id ? row.event_id : `event-${startsAt}`,
        title: typeof row.title === "string" && row.title ? row.title : "Untitled Event",
        starts_at: startsAt,
        ends_at: typeof row.ends_at === "string" && row.ends_at ? row.ends_at : startsAt,
        location: typeof row.location === "string" ? row.location : "",
        attendees,
        description,
        status,
        meet_url: isGoogleMeetUrl(meetUrl) ? meetUrl : "",
    };
}

export async function listCalendarEvents(
    opts: ApiOptions,
    from: string,
    to: string,
): Promise<CalendarEventSummary[]> {
    const q = new URLSearchParams({ from, to });
    const res = await apiFetch(`/agent/calendar/events?${q}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`listCalendarEvents ${res.status}`);
    const data = (await res.json()) as { events?: Partial<CalendarEventSummary>[]; connected?: boolean };
    return Array.isArray(data.events) ? data.events.map(normalizeCalendarEvent) : [];
}

/**
 * A recorder-only token for the Meet-recorder browser extension (BE routes/meetRecorder.ts). It can upload meeting audio and
 * nothing else; the page hands it to the extension and never keeps it.
 */
export async function pairRecorder(opts: ApiOptions): Promise<{ token: string; email: string }> {
    const res = await apiFetch(`/agent/recorder/pair`, { method: "POST", headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`pairRecorder ${res.status}`);
    const data = (await res.json()) as { token?: string; email?: string };
    if (typeof data.token !== "string") throw new Error("pairRecorder: no token");
    return { token: data.token, email: data.email ?? "" };
}

/** Google Meet transcript import (BE lib/google/meetTranscripts.ts). */
export type GoogleMeetImportState = "ok" | "not_connected" | "needs_permission" | "api_disabled" | "unavailable" | "personal_account" | "off";
export interface GoogleMeetImportStatus {
    state: GoogleMeetImportState;
    checked_at: string | null;
    imported_total: number;
    last_imported: { title: string; meeting_id: string; at: string }[];
    message?: string;
}

export async function getGoogleMeetStatus(opts: ApiOptions): Promise<GoogleMeetImportStatus> {
    const res = await apiFetch(`/agent/google-meet/status`, { headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`getGoogleMeetStatus ${res.status}`);
    return (await res.json()) as GoogleMeetImportStatus;
}

/** Check Google Meet for new transcripts now (the background sync also does, about every 10 minutes). */
export async function importGoogleMeetNow(opts: ApiOptions): Promise<GoogleMeetImportStatus> {
    const res = await apiFetch(`/agent/google-meet/import`, { method: "POST", headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`importGoogleMeetNow ${res.status}`);
    return (await res.json()) as GoogleMeetImportStatus;
}

export async function listCalendarEventsWithStatus(
    opts: ApiOptions,
    from: string,
    to: string,
): Promise<{ events: CalendarEventSummary[]; connected: boolean; email?: string }> {
    const q = new URLSearchParams({ from, to });
    const res = await apiFetch(`/agent/calendar/events?${q}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`listCalendarEvents ${res.status}`);
    const data = (await res.json()) as {
        events?: Partial<CalendarEventSummary>[];
        connected?: boolean;
        email?: string;
    };
    return {
        events: Array.isArray(data.events) ? data.events.map(normalizeCalendarEvent) : [],
        connected: Boolean(data.connected),
        email: typeof data.email === "string" ? data.email : undefined,
    };
}

/** Drain an SSE response body, invoking onEvent per `data:` frame. Shared by the
 *  live turn stream and the durable-run resume stream (one parser, no drift). */
async function consumeSse(
    res: Response,
    onEvent: (ev: Record<string, unknown>) => void,
): Promise<void> {
    if (!res.body) throw new Error("no response body");
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let sep: number;
        while ((sep = buf.indexOf("\n\n")) >= 0) {
            const block = buf.slice(0, sep);
            buf = buf.slice(sep + 2);
            for (const line of block.split("\n")) {
                if (!line.startsWith("data:")) continue;
                const payload = line.slice(5).trim();
                if (!payload) continue;
                try {
                    onEvent(JSON.parse(payload) as Record<string, unknown>);
                } catch {
                    /* ignore malformed frames */
                }
            }
        }
    }
}

/** One student row of the class view (BE/src/lib/gradebook.ts). */
export interface GradebookStudent {
    submission_id: string;
    record_id: string;
    graded_at: string;
    awarded: number;
    max: number;
    items: Record<string, number>;
    max_by_question: Record<string, number>;
}

export interface GradebookQuestion {
    question_id: string;
    graded: number;
    max: number;
    mean: number;
    full_marks: number;
    zero_marks: number;
}

export interface Gradebook {
    students: GradebookStudent[];
    questions: GradebookQuestion[];
    class_mean: number | null;
    class_max: number;
    duplicates: { submission_id: string; record_ids: string[] }[];
    needs_attention: string[];
}

export async function getGradebook(opts: ApiOptions): Promise<Gradebook> {
    const res = await apiFetch("/agent/gradebook", { headers: headers(opts), cache: "no-store" });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`gradebook ${res.status}`);
    return (await res.json()) as Gradebook;
}

/** Fetch the CSV and hand it to the browser as a download.
 *  Fetched rather than linked because the export needs the auth + product
 *  headers, which a bare <a href> cannot carry. */
export async function downloadGradebookCsv(opts: ApiOptions): Promise<void> {
    const res = await apiFetch("/agent/gradebook.csv", { headers: headers(opts), cache: "no-store" });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`gradebook.csv ${res.status}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "gradebook.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}

export interface RosterStudent {
    student_id: string;
    roster_name: string;
    student_number: string;
    class_name: string;
    kana: string;
}

export interface DomainGrade {
    grade_id: string;
    submission_id: string;
    student_id: string;
    score: string;
    rubric_id: string;
    file_record_id: string;
}

export interface RubricCriterion {
    criterion_id: string;
    label: string;
    max_points: string;
    description: string;
}

export interface RubricRecord {
    rubric_id: string;
    title: string;
    source_file_id: string;
    criteria: RubricCriterion[];
}

export async function listRoster(opts: ApiOptions): Promise<RosterStudent[]> {
    const res = await apiFetch("/agent/roster", { headers: headers(opts), cache: "no-store" });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`roster ${res.status}`);
    const data = (await res.json()) as { students: RosterStudent[] };
    return data.students ?? [];
}

export async function proposeRosterFromFile(
    opts: ApiOptions,
    fileId: string,
): Promise<{ name_hint: string | null; students: RosterStudent[] }> {
    const res = await apiFetch(
        `/agent/roster/propose-from-file?file_id=${encodeURIComponent(fileId)}`,
        { headers: headers(opts), cache: "no-store" },
    );
    if (res.status === 401) notifyUnauthorized();
    if (res.status === 404) return { name_hint: null, students: [] };
    if (!res.ok) throw new Error(`roster propose ${res.status}`);
    const data = (await res.json()) as { name_hint?: string | null; students?: RosterStudent[] };
    return {
        name_hint: typeof data.name_hint === "string" ? data.name_hint : null,
        students: data.students ?? [],
    };
}

export async function importRosterCsv(opts: ApiOptions, csv: string): Promise<{
    inserted: number;
    skipped_duplicates: number;
    students: RosterStudent[];
}> {
    const res = await apiFetch("/agent/roster", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ csv }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`roster import ${res.status}`);
    return (await res.json()) as { inserted: number; skipped_duplicates: number; students: RosterStudent[] };
}

/** Queue ungraded Education submissions for a grade draft. Teacher still seals. */
export async function autogradeSubmissions(opts: ApiOptions): Promise<{ queued: number }> {
    const res = await apiFetch("/agent/grades/autograde", {
        method: "POST",
        headers: headers(opts),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`autograde ${res.status}`);
    const data = (await res.json()) as { queued?: number };
    return { queued: typeof data.queued === "number" ? data.queued : 0 };
}

export async function listDomainGrades(opts: ApiOptions): Promise<DomainGrade[]> {
    const res = await apiFetch("/agent/grades", { headers: headers(opts), cache: "no-store" });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`grades ${res.status}`);
    const data = (await res.json()) as { grades: DomainGrade[] };
    return data.grades ?? [];
}

export async function bindGradeStudent(
    opts: ApiOptions,
    gradeId: string,
    studentId: string,
): Promise<DomainGrade> {
    const res = await apiFetch(`/agent/grades/${encodeURIComponent(gradeId)}/bind`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ student_id: studentId }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`bind ${res.status}`);
    return (await res.json()) as DomainGrade;
}

export async function listRubrics(opts: ApiOptions): Promise<RubricRecord[]> {
    const res = await apiFetch("/agent/rubrics", { headers: headers(opts), cache: "no-store" });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`rubrics ${res.status}`);
    const data = (await res.json()) as { rubrics: RubricRecord[] };
    return data.rubrics ?? [];
}

export async function upsertRubric(
    opts: ApiOptions,
    body: { title: string; rubric_id?: string; criteria: { label: string; max_points?: string }[] },
): Promise<RubricRecord> {
    const res = await apiFetch("/agent/rubrics", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify(body),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`rubric ${res.status}`);
    return (await res.json()) as RubricRecord;
}

export async function promoteRubric(opts: ApiOptions, fileId: string): Promise<RubricRecord> {
    const res = await apiFetch("/agent/rubrics/promote", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ file_id: fileId }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`promote ${res.status}`);
    return (await res.json()) as RubricRecord;
}

export async function bindGradeRubric(
    opts: ApiOptions,
    gradeId: string,
    rubricId: string,
): Promise<DomainGrade> {
    const res = await apiFetch(`/agent/grades/${encodeURIComponent(gradeId)}/bind-rubric`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ rubric_id: rubricId }),
    });
    if (res.status === 401) notifyUnauthorized();
    if (!res.ok) throw new Error(`bind rubric ${res.status}`);
    return (await res.json()) as DomainGrade;
}

export async function postTurn(
    opts: ApiOptions,
    chatId: string,
    message: string,
    onEvent: (ev: Record<string, unknown>) => void,
    webEnabled = false,
    /** The cockpit's pinned document (a selected answer sheet / source), if any.
     *  The BE validates it against the caller's namespace and scopes retrieval
     *  to it; an id the namespace does not own is dropped, never honoured. */
    documentId?: string | null,
): Promise<void> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/turns`, {
        method: "POST",
        headers: headers(opts),
        // web_enabled defaults OFF — outbound web access is opt-in per turn (the
        // 🌐 globe toggle in the composer); the BE gates the agent's web tools on it.
        // locale = the FE chrome's EN/JA toggle — the BE injects it each turn so
        // the assistant writes entirely in English or Japanese per this setting.
        body: JSON.stringify({
            message,
            web_enabled: webEnabled,
            locale: opts.locale === "ja" ? "ja" : "en",
            ...(documentId ? { document_id: documentId } : {}),
        }),
        signal: opts.signal,
    });
    if (!res.ok || !res.body) {
        throw new Error(`turn ${res.status}`);
    }
    await consumeSse(res, onEvent);
}

/** A durable run the FE can reconnect to after a page change (DURABLE-RUN-PLAN §4). */
export interface ActiveRun {
    run_id: string;
    status: string;
    started_at: string;
    persona?: string;
}

/** The newest active run for a chat, or null. Best-effort — never throws (a
 *  failed lookup just means "no resume", the live path is unaffected). */
export async function getActiveRun(opts: ApiOptions, chatId: string): Promise<ActiveRun | null> {
    try {
        const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/active-run`, {
            headers: headers(opts),
            cache: "no-store",
            signal: opts.signal,
        });
        if (!res.ok) return null;
        return ((await res.json()) as { run: ActiveRun | null }).run;
    } catch {
        return null;
    }
}

/** Replay (and poll-tail) a run's journaled events from after_seq — rebuilds an
 *  in-flight turn after a reload/return. Pass after_seq=0 to fully rebuild (the
 *  caller MUST reset that turn first; the reducer is additive). Same frame parser
 *  as the live stream. */
export async function resumeRun(
    opts: ApiOptions,
    chatId: string,
    runId: string,
    afterSeq: number,
    onEvent: (ev: Record<string, unknown>) => void,
): Promise<void> {
    const q = new URLSearchParams({ after_seq: String(afterSeq) });
    const res = await apiFetch(
        `/agent/chats/${encodeURIComponent(chatId)}/runs/${encodeURIComponent(runId)}/events?${q}`,
        { headers: headers(opts), cache: "no-store", signal: opts.signal },
    );
    if (!res.ok || !res.body) throw new Error(`resumeRun ${res.status}`);
    await consumeSse(res, onEvent);
}

/** Explicit Stop — cancels the run server-side (durable-run). Best-effort. */
export async function stopRun(opts: ApiOptions, chatId: string, runId: string): Promise<void> {
    await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/runs/${encodeURIComponent(runId)}/stop`, {
        method: "POST",
        headers: headers(opts),
    });
}

/* ── P9: original-file viewing (the bbox TRUST substrate) ──────────────── */

export interface PageImage {
    /** object URL — caller revokes via URL.revokeObjectURL when done */
    url: string;
    widthPts: number;
    heightPts: number;
    pageCount: number;
}

/** Fetch one rendered page of a stored original (PDF/image) as an object URL
 *  plus its point-space dims, so citation bboxes scale onto the real page. */
export async function getFilePage(
    opts: ApiOptions,
    fileId: string,
    page: number,
): Promise<PageImage | null> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/pages/${page}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) return null;
    const blob = await res.blob();
    return {
        url: URL.createObjectURL(blob),
        widthPts: Number(res.headers.get("x-page-width-pts")) || 595,
        heightPts: Number(res.headers.get("x-page-height-pts")) || 842,
        pageCount: Number(res.headers.get("x-page-count")) || 1,
    };
}

/** Fetch browser-playable audio (server transcodes QTA / FLAC / etc. to MP3). */
export async function getFileAudioUrl(opts: ApiOptions, fileId: string): Promise<string | null> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/audio`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) return null;
    const blob = await res.blob();
    return URL.createObjectURL(blob);
}

/** Fetch the stored original bytes (download / inline text preview). */
/** An office document rendered to PDF for display (LibreOffice on the sidecar).
 *  Null when the host has no converter — the caller falls back to the
 *  reconstructed preview rather than showing a broken viewer. */
export async function getFilePdf(opts: ApiOptions, fileId: string): Promise<Blob | null> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/pdf`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) return null;
    return res.blob();
}

export async function getFileContent(opts: ApiOptions, fileId: string): Promise<Blob | null> {
    const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/content`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) return null;
    return res.blob();
}

/** Fetch the GBrain-extracted text of an ingested doc (the docx/xlsx-blank fix:
 *  formats that don't render get their concatenated chunk text). Fail-soft → null. */
export async function getFileText(opts: ApiOptions, fileId: string): Promise<string | null> {
    try {
        const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/text`, {
            headers: headers(opts),
            cache: "no-store",
        });
        if (!res.ok) return null;
        const data = (await res.json()) as { text?: string };
        return typeof data.text === "string" ? data.text : null;
    } catch {
        return null;
    }
}

/** A structured "original" preview block (the faithful office-doc render): a
 *  paragraph (text), a table (rows of cells), or a sheet heading (xlsx tab). */
export interface FilePreviewBlock {
    kind: string;
    text?: string;
    rows?: string[][];
}

export interface FilePreview {
    preview_kind: string;
    blocks: FilePreviewBlock[];
}

/** Fetch a faithful structured "original" preview of an office/text doc
 *  (docx paragraphs+tables, xlsx sheets, csv, plain text) — modeled on the
 *  deterministic python-docx/openpyxl render, NOT flat extracted text.
 *  Fail-soft → null (the BE itself fails soft to {unsupported, []}). */
export async function getFilePreview(
    opts: ApiOptions,
    fileId: string,
): Promise<FilePreview | null> {
    try {
        const res = await apiFetch(`/agent/files/${encodeURIComponent(fileId)}/preview`, {
            headers: headers(opts),
            cache: "no-store",
        });
        if (!res.ok) return null;
        const data = (await res.json()) as Partial<FilePreview>;
        if (typeof data.preview_kind !== "string" || !Array.isArray(data.blocks)) return null;
        return { preview_kind: data.preview_kind, blocks: data.blocks as FilePreviewBlock[] };
    } catch {
        return null;
    }
}


/** P9·2: answer a pending mid-run clarify question (unblocks the agent). */
export async function answerClarify(
    opts: ApiOptions,
    runId: string,
    clarifyId: string,
    response: string,
): Promise<void> {
    const res = await apiFetch("/agent/clarify", {
        method: "POST",
        headers: { ...headers(opts), "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: runId, clarify_id: clarifyId, response }),
    });
    if (!res.ok) throw new Error(`answerClarify ${res.status}`);
}

export interface UiPlanPayload {
    instruction: string;
    page: string;
    locale: "en" | "ja";
    elements: Array<{
        id: string;
        role: string;
        label: string;
        value?: string;
        moat?: string;
        href?: string;
    }>;
    history: string[];
}

export interface UiPlanResponse {
    action: string;
    target_id?: string;
    value?: string;
    reason: string;
    moat_kind?: string;
}

/** PageAgent lane — one planned DOM step via on-prem fast-lane (BE /agent/ui/plan). */
export async function planUiStep(opts: ApiOptions, payload: UiPlanPayload): Promise<UiPlanResponse> {
    const res = await apiFetch("/agent/ui/plan", {
        method: "POST",
        headers: { ...headers(opts), "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: opts.signal,
    });
    if (res.status === 503) throw new Error("page_agent_disabled");
    if (!res.ok) throw new Error(`ui/plan ${res.status}`);
    const data = (await res.json()) as { plan?: UiPlanResponse };
    if (!data.plan) throw new Error("ui/plan_empty");
    return data.plan;
}

/** The compose form's fields, exactly as typed. A forward is a `new` email whose body happens to be pre-filled. */
export type ComposeIntentInput =
    | { mode: "new"; to: string; cc?: string; subject: string; body: string }
    | { mode: "reply"; thread_id: string; to: string; cc?: string; subject: string; body: string };

/** The pending draft Core minted from the form — the same shape an agent's approval_draft frame carries. */
export interface ComposedDraft {
    draft_id: string;
    action_kind: string;
    title: string;
    summary: string;
    expires_at: string;
    /** The SIGNED body (what the seal approves). The token never reaches the client. */
    body?: Record<string, string>;
}

/**
 * Mint an email draft straight from the compose form (BE POST /agent/inbox/compose-intent). No model reads the
 * fields: a forwarded body is an outsider's text, not an instruction. Nothing is sent — the draft waits for the human
 * seal on its approval card. `error` is the BE's reason code (invalid_to, draft_too_large, …) or "network".
 */
export async function postComposeIntent(
    opts: ApiOptions,
    input: ComposeIntentInput,
): Promise<{ ok: true; draft: ComposedDraft } | { ok: false; error: string }> {
    const res = await apiFetch("/agent/inbox/compose-intent", {
        method: "POST",
        headers: headers(opts),
        cache: "no-store",
        body: JSON.stringify(input),
    }).catch(() => null);
    if (!res) return { ok: false, error: "network" };
    const data = (await res.json().catch(() => null)) as { draft?: ComposedDraft; error?: unknown } | null;
    if (!res.ok || !data?.draft) {
        return { ok: false, error: typeof data?.error === "string" ? data.error : `http_${res.status}` };
    }
    return { ok: true, draft: data.draft };
}

/**
 * A dock turn: `postTurn` plus the page's context as its OWN field. The BE fences that context as untrusted data
 * (an invite description or a mail subject on screen was written by someone else) instead of it reading as part of
 * the user's ask.
 */
export async function postDockTurn(
    opts: ApiOptions,
    chatId: string,
    message: string,
    pageContext: string | null | undefined,
    onEvent: (ev: Record<string, unknown>) => void,
    documentId?: string | null,
    /** A project page's dock: Core answers from that project's documents and files the chat in it. */
    projectId?: string | null,
): Promise<void> {
    const res = await apiFetch(`/agent/chats/${encodeURIComponent(chatId)}/turns`, {
        method: "POST",
        headers: headers(opts),
        // The dock has no globe: its turns never reach the web.
        body: JSON.stringify({
            message,
            web_enabled: false,
            locale: opts.locale === "ja" ? "ja" : "en",
            ...(pageContext ? { page_context: pageContext } : {}),
            ...(documentId ? { document_id: documentId } : {}),
            ...(projectId ? { project_id: projectId } : {}),
        }),
        signal: opts.signal,
    });
    if (!res.ok || !res.body) {
        throw new Error(`turn ${res.status}`);
    }
    await consumeSse(res, onEvent);
}

/** The request helpers, for clients kept in their own modules (lib/projectsClient.ts). */
export { apiFetch as coreApiFetch, headers as coreHeaders };

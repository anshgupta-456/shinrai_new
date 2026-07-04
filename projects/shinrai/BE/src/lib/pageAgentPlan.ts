/**
 * pageAgentPlan.ts — DOM-text UI planner for in-page PageAgent lane (P9·2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Fast-lane LLM plans the next safe UI action from a text DOM snapshot.
 * Governed writes (moat surfaces) must return moat_handoff — never click/fill.
 */
import { llmComplete, type LlmMessage } from "./llm.ts";

export type UiActionKind =
    | "click"
    | "fill"
    | "scroll"
    | "navigate"
    | "done"
    | "moat_handoff";

export interface DomElementSnap {
    id: string;
    role: string;
    label: string;
    value?: string;
    moat?: string;
    href?: string;
}

export interface UiPlanRequest {
    instruction: string;
    page: string;
    locale: "en" | "ja";
    elements: DomElementSnap[];
    history: string[];
}

export interface UiPlanResult {
    action: UiActionKind;
    target_id?: string;
    value?: string;
    reason: string;
    moat_kind?: string;
}

const MAX_ELEMENTS = 120;
const MAX_INSTRUCTION = 500;
const MAX_HISTORY = 8;

const SYSTEM_EN = `You are SHINRAI PageAgent — an in-page UI assistant for a bilingual enterprise workspace.
You receive a JSON list of interactive DOM elements (id, role, label, optional moat tag).
Return ONE next step as JSON: {"action":"click|fill|scroll|navigate|done|moat_handoff","target_id":"pa-N","value":"","reason":"..."}

Rules:
- NEVER plan click/fill on elements whose moat field is set — use action moat_handoff with that moat kind instead.
- navigate only for same-app paths starting with / (factory/corporate/education).
- fill only text inputs/textareas/selects; value in "value".
- scroll: target_id optional (scroll main content).
- done when the user instruction is satisfied or impossible.
- Prefer minimal steps; do not invent element ids.`;

const SYSTEM_JA = `あなたは SHINRAI PageAgent — 企業向けワークスペースのページ内 UI アシスタントです。
インタラクティブ要素一覧 (id, role, label, moat) から次の 1 手を JSON で返してください:
{"action":"click|fill|scroll|navigate|done|moat_handoff","target_id":"pa-N","value":"","reason":"..."}

ルール:
- moat 属性がある要素への click/fill は禁止 — moat_handoff を使う。
- navigate は / で始まる同一アプリ内パスのみ。
- 不要な手順は避け、存在しない id を捏造しない。`;

function sanitizeElements(raw: unknown): DomElementSnap[] {
    if (!Array.isArray(raw)) return [];
    const out: DomElementSnap[] = [];
    for (const item of raw.slice(0, MAX_ELEMENTS)) {
        if (!item || typeof item !== "object") continue;
        const o = item as Record<string, unknown>;
        const id = typeof o.id === "string" ? o.id.slice(0, 32) : "";
        const role = typeof o.role === "string" ? o.role.slice(0, 32) : "unknown";
        const label = typeof o.label === "string" ? o.label.slice(0, 200) : "";
        if (!id || !label) continue;
        const snap: DomElementSnap = { id, role, label };
        if (typeof o.value === "string") snap.value = o.value.slice(0, 500);
        if (typeof o.moat === "string") snap.moat = o.moat.slice(0, 64);
        if (typeof o.href === "string" && o.href.startsWith("/")) snap.href = o.href.slice(0, 300);
        out.push(snap);
    }
    return out;
}

export function parseUiPlanRequest(body: Record<string, unknown>): UiPlanRequest | null {
    const instruction = typeof body.instruction === "string" ? body.instruction.trim().slice(0, MAX_INSTRUCTION) : "";
    const page = typeof body.page === "string" ? body.page.trim().slice(0, 64) : "";
    const locale = body.locale === "ja" ? "ja" : "en";
    if (!instruction || !page) return null;
    const elements = sanitizeElements(body.elements);
    const history = Array.isArray(body.history)
        ? body.history
              .filter((h): h is string => typeof h === "string")
              .slice(-MAX_HISTORY)
              .map((h) => h.slice(0, 300))
        : [];
    return { instruction, page, locale, elements, history };
}

function findMoat(elements: DomElementSnap[], targetId: string | undefined): string | undefined {
    if (!targetId) return undefined;
    return elements.find((e) => e.id === targetId)?.moat;
}

export function coerceUiPlan(raw: string, elements: DomElementSnap[]): UiPlanResult {
    let parsed: Record<string, unknown>;
    try {
        parsed = JSON.parse(raw) as Record<string, unknown>;
    } catch {
        return { action: "done", reason: "planner_parse_failed" };
    }
    const actionRaw = typeof parsed.action === "string" ? parsed.action : "done";
    const allowed: UiActionKind[] = ["click", "fill", "scroll", "navigate", "done", "moat_handoff"];
    const action = allowed.includes(actionRaw as UiActionKind) ? (actionRaw as UiActionKind) : "done";
    const target_id = typeof parsed.target_id === "string" ? parsed.target_id.slice(0, 32) : undefined;
    const value = typeof parsed.value === "string" ? parsed.value.slice(0, 500) : undefined;
    const reason = typeof parsed.reason === "string" ? parsed.reason.slice(0, 400) : "";

    const moat = findMoat(elements, target_id);
    if (moat && (action === "click" || action === "fill")) {
        return { action: "moat_handoff", moat_kind: moat, target_id, reason: reason || "moat_surface" };
    }
    if (action === "moat_handoff") {
        const moat_kind =
            typeof parsed.moat_kind === "string"
                ? parsed.moat_kind.slice(0, 64)
                : moat || "governed_write";
        return { action, target_id, reason, moat_kind };
    }
    return { action, target_id, value, reason };
}

export async function planUiStep(req: UiPlanRequest): Promise<UiPlanResult> {
    const system = req.locale === "ja" ? SYSTEM_JA : SYSTEM_EN;
    const userPayload = {
        page: req.page,
        instruction: req.instruction,
        elements: req.elements,
        history: req.history,
    };
    const messages: LlmMessage[] = [
        { role: "system", content: system },
        { role: "user", content: JSON.stringify(userPayload) },
    ];
    const raw = await llmComplete(messages, {
        fast: true,
        json: true,
        maxTokens: 512,
        temperature: 0.1,
        timeoutMs: 45_000,
    });
    return coerceUiPlan(raw, req.elements);
}

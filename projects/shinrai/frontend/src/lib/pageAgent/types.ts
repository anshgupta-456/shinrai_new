/** PageAgent lane — shared types (DOM-text UI control, moat-safe). */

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

export interface UiPlanResult {
    action: UiActionKind;
    target_id?: string;
    value?: string;
    reason: string;
    moat_kind?: string;
}

export const PAGE_AGENT_ID_ATTR = "data-page-agent-id";
export const MOAT_ATTR = "data-shinrai-moat";

export const MOAT_HANDOFF_EVENT = "shinrai:moat-handoff";

export interface MoatHandoffDetail {
    moatKind: string;
    page: string;
    prompt: string;
}

/**
 * moatGuard.ts — block governed writes on moat-tagged surfaces.
 */
import { dockAsk } from "@/components/dock/AssistantDock";
import { MOAT_ATTR, MOAT_HANDOFF_EVENT, type MoatHandoffDetail } from "./types";
import { elementByPageAgentId } from "./domSnapshot";

export function moatKindOnElement(el: Element | null): string | null {
    if (!el) return null;
    const direct = el.getAttribute(MOAT_ATTR);
    if (direct) return direct;
    const closest = el.closest(`[${MOAT_ATTR}]`);
    return closest?.getAttribute(MOAT_ATTR) ?? null;
}

export function moatKindForTarget(targetId: string | undefined): string | null {
    if (!targetId) return null;
    return moatKindOnElement(elementByPageAgentId(targetId));
}

export function handoffToMoat(detail: MoatHandoffDetail): void {
    window.dispatchEvent(new CustomEvent(MOAT_HANDOFF_EVENT, { detail }));
    dockAsk(detail.page, detail.prompt);
}

export function buildMoatPrompt(moatKind: string, instruction: string, locale: string): string {
    if (locale === "ja") {
        return `【PageAgent→Moat】${instruction}\nこの操作は承認が必要です（${moatKind}）。Assistant で下書きを作成し、信頼のハンコで承認してください。`;
    }
    return `[PageAgent→Moat] ${instruction}\nThis action requires approval (${moatKind}). Draft via Assistant and seal with the trust hanko.`;
}

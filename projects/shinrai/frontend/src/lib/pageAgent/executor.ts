/**
 * executor.ts — apply one safe DOM action (fail-closed on moat).
 */
import { elementByPageAgentId } from "./domSnapshot";
import { buildMoatPrompt, handoffToMoat, moatKindForTarget, moatKindOnElement } from "./moatGuard";
import type { UiPlanResult } from "./types";

export interface ExecuteContext {
    page: string;
    locale: string;
    instruction: string;
    navigate: (path: string) => void;
}

export type ExecuteOutcome =
    | { ok: true; summary: string }
    | { ok: false; summary: string; stop: boolean };

export function executeUiPlan(plan: UiPlanResult, ctx: ExecuteContext): ExecuteOutcome {
    if (plan.action === "done") {
        return { ok: true, summary: plan.reason || "done" };
    }

    if (plan.action === "moat_handoff") {
        const kind = plan.moat_kind || "governed_write";
        handoffToMoat({
            moatKind: kind,
            page: ctx.page,
            prompt: buildMoatPrompt(kind, ctx.instruction, ctx.locale),
        });
        return { ok: true, summary: `moat_handoff:${kind}` };
    }

    if (plan.action === "navigate") {
        const el = plan.target_id ? elementByPageAgentId(plan.target_id) : null;
        const href =
            (el instanceof HTMLAnchorElement ? el.getAttribute("href") : null) ||
            (plan.value?.startsWith("/") ? plan.value : null);
        if (!href || !href.startsWith("/")) {
            return { ok: false, summary: "invalid_navigate", stop: false };
        }
        ctx.navigate(href);
        return { ok: true, summary: `navigate:${href}` };
    }

    if (plan.action === "scroll") {
        const el = plan.target_id ? elementByPageAgentId(plan.target_id) : null;
        const target =
            el instanceof HTMLElement
                ? el
                : (document.getElementById("shinrai-main") as HTMLElement | null) || document.documentElement;
        target.scrollIntoView({ behavior: "smooth", block: "center" });
        return { ok: true, summary: "scroll" };
    }

    const moat = moatKindForTarget(plan.target_id);
    if (moat) {
        handoffToMoat({
            moatKind: moat,
            page: ctx.page,
            prompt: buildMoatPrompt(moat, ctx.instruction, ctx.locale),
        });
        return { ok: true, summary: `blocked_moat:${moat}` };
    }

    const el = plan.target_id ? elementByPageAgentId(plan.target_id) : null;
    if (!el || !(el instanceof HTMLElement)) {
        return { ok: false, summary: "missing_target", stop: false };
    }

    if (plan.action === "click") {
        if (moatKindOnElement(el)) {
            const kind = moatKindOnElement(el)!;
            handoffToMoat({
                moatKind: kind,
                page: ctx.page,
                prompt: buildMoatPrompt(kind, ctx.instruction, ctx.locale),
            });
            return { ok: true, summary: `blocked_moat:${kind}` };
        }
        el.click();
        return { ok: true, summary: `click:${plan.target_id}` };
    }

    if (plan.action === "fill") {
        if (moatKindOnElement(el)) {
            const kind = moatKindOnElement(el)!;
            handoffToMoat({
                moatKind: kind,
                page: ctx.page,
                prompt: buildMoatPrompt(kind, ctx.instruction, ctx.locale),
            });
            return { ok: true, summary: `blocked_moat:${kind}` };
        }
        const value = plan.value ?? "";
        if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
            const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
            setter?.call(el, value);
            el.dispatchEvent(new Event("input", { bubbles: true }));
            el.dispatchEvent(new Event("change", { bubbles: true }));
            return { ok: true, summary: `fill:${plan.target_id}` };
        }
        if (el instanceof HTMLSelectElement) {
            el.value = value;
            el.dispatchEvent(new Event("change", { bubbles: true }));
            return { ok: true, summary: `fill:${plan.target_id}` };
        }
        return { ok: false, summary: "not_fillable", stop: false };
    }

    return { ok: false, summary: "unknown_action", stop: true };
}

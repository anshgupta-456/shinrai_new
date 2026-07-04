/**
 * domSnapshot.ts — serialize interactive DOM as text (PageAgent pattern).
 */
import { MOAT_ATTR, PAGE_AGENT_ID_ATTR, type DomElementSnap } from "./types";

const INTERACTIVE =
    'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="tab"],[role="menuitem"],[contenteditable="true"]';

const SKIP_SELECTOR = "[data-page-agent-ignore],script,style,noscript,svg,path";

function labelOf(el: Element): string {
    const aria = el.getAttribute("aria-label");
    if (aria) return aria.trim();
    const labelled = el.getAttribute("aria-labelledby");
    if (labelled) {
        const parts = labelled
            .split(/\s+/)
            .map((id) => document.getElementById(id)?.textContent?.trim())
            .filter(Boolean);
        if (parts.length) return parts.join(" ");
    }
    const title = el.getAttribute("title");
    if (title) return title.trim();
    const text = (el as HTMLElement).innerText?.replace(/\s+/g, " ").trim();
    if (text && text.length <= 120) return text;
    const name = el.getAttribute("name");
    if (name) return name;
    const placeholder = el.getAttribute("placeholder");
    if (placeholder) return placeholder;
    return el.tagName.toLowerCase();
}

function roleOf(el: Element): string {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === "a") return "link";
    if (tag === "button") return "button";
    if (tag === "input") return (el as HTMLInputElement).type || "textbox";
    if (tag === "textarea") return "textbox";
    if (tag === "select") return "combobox";
    return tag;
}

function isVisible(el: Element): boolean {
    if (!(el instanceof HTMLElement)) return false;
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
}

/** Assign stable ids and return snapshot list (max 120). */
export function captureDomSnapshot(root: ParentNode = document.body, max = 120): DomElementSnap[] {
    const nodes = Array.from(root.querySelectorAll(INTERACTIVE)).filter(
        (el) => !el.closest(SKIP_SELECTOR) && isVisible(el),
    );
    const out: DomElementSnap[] = [];
    let n = 0;
    for (const el of nodes) {
        if (n >= max) break;
        n += 1;
        const id = `pa-${n}`;
        el.setAttribute(PAGE_AGENT_ID_ATTR, id);
        const snap: DomElementSnap = {
            id,
            role: roleOf(el),
            label: labelOf(el).slice(0, 200),
        };
        const moat = el.getAttribute(MOAT_ATTR);
        if (moat) snap.moat = moat;
        if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
            snap.value = el.value.slice(0, 200);
        }
        if (el instanceof HTMLSelectElement) {
            snap.value = el.value;
        }
        if (el instanceof HTMLAnchorElement && el.pathname.startsWith("/")) {
            snap.href = el.getAttribute("href")?.slice(0, 300) ?? undefined;
        }
        out.push(snap);
    }
    return out;
}

export function elementByPageAgentId(id: string): Element | null {
    return document.querySelector(`[${PAGE_AGENT_ID_ATTR}="${CSS.escape(id)}"]`);
}

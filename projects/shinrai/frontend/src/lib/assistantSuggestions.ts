import type { Messages, Product } from "@/lib/i18n";

/** Chip label + governed prompt sent to the agent (dock + assistant pattern). */
export interface AssistantSuggestion {
    label: string;
    prompt: string;
}

export function starterSuggestions(
    product: Product,
    messages: Messages,
): AssistantSuggestion[] {
    if (product === "education") {
        return [
            { label: messages.heroEdu1, prompt: messages.heroEdu1Prompt },
            { label: messages.heroEdu2, prompt: messages.heroEdu2Prompt },
            { label: messages.heroEdu3, prompt: messages.heroEdu3Prompt },
        ];
    }
    if (product === "corporate") {
        return [
            { label: messages.heroCorp1, prompt: messages.heroCorp1Prompt },
            { label: messages.heroCorp2, prompt: messages.heroCorp2Prompt },
            { label: messages.heroCorp3, prompt: messages.heroCorp3Prompt },
        ];
    }
    if (product === "factory") {
        return [
            { label: messages.heroFact1, prompt: messages.heroFact1Prompt },
            { label: messages.heroFact2, prompt: messages.heroFact2Prompt },
            { label: messages.heroFact3, prompt: messages.heroFact3Prompt },
        ];
    }
    throw new TypeError("Invalid Core product");
}

export function normalizeSuggestions(raw: unknown): AssistantSuggestion[] {
    if (!Array.isArray(raw)) return [];
    const out: AssistantSuggestion[] = [];
    for (const item of raw) {
        if (typeof item === "string" && item.trim()) {
            out.push({ label: item.trim(), prompt: item.trim() });
        } else if (
            item &&
            typeof item === "object" &&
            typeof (item as { label?: unknown }).label === "string"
        ) {
            const label = (item as { label: string }).label.trim();
            const prompt =
                typeof (item as { prompt?: unknown }).prompt === "string"
                    ? (item as { prompt: string }).prompt.trim()
                    : label;
            if (label) out.push({ label, prompt: prompt || label });
        }
        if (out.length >= 3) break;
    }
    return out;
}

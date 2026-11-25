/**
 * projectLinks.ts — pure helpers for Projects pages (no network): where an item opens, how a typed list is read.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
export type ProjectItemKind = "email_thread" | "file" | "meeting" | "chat";

/** Where an item lives in SHINRAI: the page that opens it. */
export function itemHref(product: string, kind: ProjectItemKind, id: string): string {
    const q = encodeURIComponent(id);
    if (kind === "email_thread") return `/${product}/email?thread=${q}`;
    if (kind === "file") return `/${product}/files?file=${q}`;
    if (kind === "meeting") return `/${product}/meetings?meeting=${q}`;
    return `/${product}/assistant?chat=${q}`;
}

/** Comma / newline separated text → a clean list (the create and edit forms). */
export function splitList(text: string): string[] {
    return text
        .split(/[,\n;、，]/)
        .map((s) => s.trim())
        .filter(Boolean);
}

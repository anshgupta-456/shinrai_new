import type { ChatRow } from "@/lib/coreClient";

/** Sidebar / history label — the opening user question, not the latest assistant reply. */
export function chatQuestionLabel(c: ChatRow, untitled: string): string {
    const title = c.title?.trim();
    if (title && !title.startsWith("✦")) return title;
    return untitled;
}

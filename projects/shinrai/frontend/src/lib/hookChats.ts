/**
 * hookChats.ts — chat-id scopes for dock vs webhook ledger (E-019).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * `hook:<route>` is the durable deliver_only record. AssistantDock only lists
 * `dock-<page>` conversations so that third-party LMS text never becomes the
 * next grading turn's history. The inbox surface reads these rows; it does
 * not resume them as a chat.
 */
import type { ChatRow } from "./coreClient";

export function isHookChat(chatId: string): boolean {
    return chatId.startsWith("hook:") && chatId.slice("hook:".length).length > 0;
}

export function isDockPageChat(chatId: string, page: string): boolean {
    return chatId === `dock-${page}` || chatId.startsWith(`dock-${page}-`);
}

export function hookChatsOf(rows: readonly ChatRow[]): ChatRow[] {
    return rows.filter((c) => isHookChat(c.chat_id));
}

export function hookRouteOf(chatId: string): string {
    return isHookChat(chatId) ? chatId.slice("hook:".length) : "";
}

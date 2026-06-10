import type { Product } from "./i18n";

const PRODUCT_HEADER = "x-shinrai-product";

export interface ApiOptions {
    token: string;
    product: Product;
    signal?: AbortSignal;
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
}

export async function listChats(opts: ApiOptions): Promise<ChatRow[]> {
    const res = await fetch("/agent/chats", { headers: headers(opts), cache: "no-store" });
    if (!res.ok) throw new Error(`listChats ${res.status}`);
    const data = (await res.json()) as { chats: ChatRow[] };
    return data.chats;
}

export async function upsertChat(
    opts: ApiOptions,
    chat: { chat_id: string; title: string },
): Promise<ChatRow> {
    const res = await fetch("/agent/chats", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify(chat),
    });
    if (!res.ok) throw new Error(`upsertChat ${res.status}`);
    const data = (await res.json()) as { chat: ChatRow };
    return data.chat;
}

export async function listApprovals(opts: ApiOptions, status = "pending"): Promise<ApprovalRow[]> {
    const res = await fetch(`/agent/approvals?status=${encodeURIComponent(status)}`, {
        headers: headers(opts),
        cache: "no-store",
    });
    if (!res.ok) throw new Error(`listApprovals ${res.status}`);
    const data = (await res.json()) as { approvals: ApprovalRow[] };
    return data.approvals;
}

export async function approveDraft(opts: ApiOptions, draftId: string): Promise<void> {
    const res = await fetch("/agent/approve", {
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
    const res = await fetch("/agent/reject", {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ draft_id: draftId }),
    });
    if (!res.ok) throw new Error(`reject ${res.status}`);
}

export async function postTurn(
    opts: ApiOptions,
    chatId: string,
    message: string,
    onEvent: (ev: Record<string, unknown>) => void,
): Promise<void> {
    const res = await fetch(`/agent/chats/${encodeURIComponent(chatId)}/turns`, {
        method: "POST",
        headers: headers(opts),
        body: JSON.stringify({ message }),
        signal: opts.signal,
    });
    if (!res.ok || !res.body) {
        throw new Error(`turn ${res.status}`);
    }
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

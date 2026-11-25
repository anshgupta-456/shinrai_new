/**
 * recorderExtension.ts — the SHINRAI web app's side of the Meet-recorder browser extension.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The extension puts a small script on SHINRAI pages. This file talks to it with window.postMessage: ask whether it is
 * installed and paired, pair it (giving it a recorder-only token, which cannot be used for anything else), and tell it which
 * SHINRAI meeting a Google Meet link belongs to. The extension never hands the token back.
 *
 * Plain functions over an injected window, so they can be tested without a browser.
 */

export interface BridgeWindow {
    addEventListener(type: "message", fn: (e: MessageEvent) => void): void;
    removeEventListener(type: "message", fn: (e: MessageEvent) => void): void;
    postMessage(message: unknown, targetOrigin: string): void;
    location: { origin: string };
}

export type BridgeReply = {
    ok?: boolean;
    error?: string;
    paired?: boolean;
    email?: string;
    version?: string;
    /** record: Meet tabs of that meeting open, and how many started recording now */
    tabs?: number;
    started?: number;
};

export interface RecorderBridge {
    /** Is the extension installed on this browser, and paired with a SHINRAI server? null = not installed (no answer). */
    ping(): Promise<{ installed: true; paired: boolean; email: string; version: string } | null>;
    pair(opts: { token: string; apiBase: string; email: string }): Promise<BridgeReply | null>;
    unpair(): Promise<BridgeReply | null>;
    /** Say which SHINRAI meeting this Meet code is, before the Meet tab opens. */
    expect(opts: { code: string; meetingId: string; title: string }): Promise<BridgeReply | null>;
    /** The person pressed "Record this Meet": record it in the Meet tab now, or as soon as they join it. */
    record(opts: { code: string; meetingId: string; title: string }): Promise<BridgeReply | null>;
    dispose(): void;
}

/** "abc-mnop-xyz" from a Google Meet link; "" when it is not one. */
export function meetCodeOf(url: string): string {
    try {
        const u = new URL(url.trim());
        if (u.protocol !== "https:" || u.hostname.toLowerCase() !== "meet.google.com") return "";
        const m = /^\/([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})(?:[/?#]|$)/i.exec(u.pathname);
        return m ? m[1]!.toLowerCase() : "";
    } catch {
        return "";
    }
}

export function createRecorderBridge(win: BridgeWindow, opts: { timeoutMs?: number } = {}): RecorderBridge {
    const timeoutMs = opts.timeoutMs ?? 1500;
    let nextId = 1;
    const waiting = new Map<number, (r: BridgeReply | null) => void>();

    const onMessage = (e: MessageEvent) => {
        // only the extension's own script on THIS page answers (same window, same origin)
        if ((e as { source?: unknown }).source !== (win as unknown) || e.origin !== win.location.origin) return;
        const d = e.data as { source?: string; type?: string; id?: number } & BridgeReply;
        if (!d || d.source !== "shinrai-recorder" || typeof d.id !== "number") return;
        const done = waiting.get(d.id);
        if (!done) return;
        waiting.delete(d.id);
        done(d);
    };
    win.addEventListener("message", onMessage);

    function request(type: string, payload: Record<string, string> = {}): Promise<BridgeReply | null> {
        return new Promise((resolve) => {
            const id = nextId++;
            const timer = setTimeout(() => {
                waiting.delete(id);
                resolve(null);
            }, timeoutMs);
            waiting.set(id, (r) => {
                clearTimeout(timer);
                resolve(r);
            });
            win.postMessage({ source: "shinrai-page", type, id, ...payload }, win.location.origin);
        });
    }

    return {
        async ping() {
            const r = await request("ping");
            if (!r || r.error === "extension_unavailable") return null;
            return { installed: true, paired: r.paired === true, email: r.email ?? "", version: r.version ?? "" };
        },
        pair: (o) => request("pair", { token: o.token, apiBase: o.apiBase, email: o.email }),
        unpair: () => request("unpair"),
        expect: (o) => request("expect", { code: o.code, meetingId: o.meetingId, title: o.title }),
        record: (o) => request("record", { code: o.code, meetingId: o.meetingId, title: o.title }),
        dispose() {
            win.removeEventListener("message", onMessage);
            waiting.forEach((done) => done(null));
            waiting.clear();
        },
    };
}

/**
 * What "Join Google Meet" does besides opening Meet. It NEVER opens the browser's screen-share dialog (it used to, every
 * time the extension was not paired): with the extension installed the meeting is announced to it — after pairing it
 * first, when it is not paired yet — and the extension asks inside the Meet tab; without it, nothing is recorded and the
 * page points to the extension.
 */
export function joinPlan(opts: { installed: boolean | null; paired: boolean; url: string }): "announce" | "pair_then_announce" | "open_only" | "none" {
    if (meetCodeOf(opts.url) === "") return "none";
    if (opts.installed !== true) return "open_only";
    return opts.paired ? "announce" : "pair_then_announce";
}

/**
 * What "Record this Meet" uses: the extension (records inside the Meet tab, no dialog) whenever it is installed; the
 * browser's tab-share capture only when it is not, and only on that explicit click.
 */
export function meetRecordPlan(opts: { installed: boolean | null; url: string }): "extension" | "screen_share" | "none" {
    if (meetCodeOf(opts.url) === "") return opts.installed === true ? "none" : "screen_share";
    return opts.installed === true ? "extension" : "screen_share";
}

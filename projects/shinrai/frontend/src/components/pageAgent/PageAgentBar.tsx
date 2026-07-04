"use client";

/**
 * PageAgentBar — in-page DOM control lane (Alibaba PageAgent pattern, SHINRAI moat-safe).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { runPageAgent } from "@/lib/pageAgent/runner";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

function pageAgentEnabled(): boolean {
    if (typeof process !== "undefined" && process.env.NEXT_PUBLIC_SHINRAI_PAGE_AGENT === "0") {
        return false;
    }
    return true;
}

function pageKeyFromPath(pathname: string): string {
    const parts = pathname.split("/").filter(Boolean);
    return parts[1] ?? "assistant";
}

export function PageAgentBar() {
    const { session, product, messages, locale } = useApp();
    const pathname = usePathname();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const [status, setStatus] = useState<string | null>(null);

    const page = useMemo(() => pageKeyFromPath(pathname), [pathname]);
    const enabled = pageAgentEnabled() && session && page !== "assistant";

    const navigate = useCallback(
        (path: string) => {
            router.push(path);
        },
        [router],
    );

    const run = useCallback(async () => {
        const instruction = input.trim();
        if (!instruction || !session || busy) return;
        setBusy(true);
        setStatus(null);
        const api = { token: session.token, product, locale };
        try {
            const result = await runPageAgent({
                instruction,
                page,
                api,
                navigate,
                onStep: (_step, plan, outcome) => {
                    setStatus(`${plan.action} → ${outcome}`);
                },
            });
            setStatus(result.summary);
            if (result.ok) setInput("");
        } catch (err) {
            setStatus(err instanceof Error ? err.message : "failed");
        } finally {
            setBusy(false);
        }
    }, [input, session, busy, product, locale, page, navigate]);

    if (!enabled) return null;

    return (
        <div className="page-agent-bar" data-page-agent-ignore>
            {!open ? (
                <button
                    type="button"
                    className="page-agent-bar-toggle shinrai-btn shinrai-btn-ghost"
                    aria-expanded={false}
                    onClick={() => setOpen(true)}
                >
                    {messages.pageAgentToggle}
                </button>
            ) : (
                <div className="page-agent-bar-panel shinrai-card" role="region" aria-label={messages.pageAgentTitle}>
                    <div className="page-agent-bar-header">
                        <span className="font-display text-sm font-semibold">{messages.pageAgentTitle}</span>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                            aria-label={messages.close}
                            onClick={() => setOpen(false)}
                        >
                            ×
                        </button>
                    </div>
                    <p className="page-agent-bar-hint text-xs text-[var(--color-muted)]">{messages.pageAgentHint}</p>
                    <div className="page-agent-bar-row">
                        <input
                            type="text"
                            className="shinrai-input flex-1"
                            placeholder={messages.pageAgentPlaceholder}
                            value={input}
                            disabled={busy}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={(e) => {
                                if (e.key === "Enter") void run();
                            }}
                        />
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary shrink-0"
                            disabled={busy || !input.trim()}
                            onClick={() => void run()}
                        >
                            {busy ? messages.pageAgentRunning : messages.pageAgentRun}
                        </button>
                    </div>
                    {status && (
                        <p className="page-agent-bar-status text-xs text-[var(--color-muted)]" aria-live="polite">
                            {status}
                        </p>
                    )}
                </div>
            )}
        </div>
    );
}

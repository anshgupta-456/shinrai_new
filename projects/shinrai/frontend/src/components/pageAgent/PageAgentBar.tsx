"use client";

/**
 * PageAgentBar — in-page control lane. On Sketch: CAD copilot (source vs addition provenance).
 * Other pages: DOM PageAgent pattern (moat-safe).
 */
import { useApp } from "@/lib/app-context";
import {
    instructFactoryJob,
    type FactoryInstructResult,
    type FactoryJob,
} from "@/lib/coreClient";
import { toggleAssistantDock } from "@/lib/dockLauncher";
import { runPageAgent } from "@/lib/pageAgent/runner";
import {
    getSketchCopilotContext,
    notifySketchJobUpdated,
    SKETCH_CONTEXT_EVENT,
    type SketchCopilotContext,
} from "@/lib/sketchCopilot";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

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

function isInstructResult(v: unknown): v is FactoryInstructResult {
    return Boolean(v && typeof v === "object" && "status" in v && !("id" in v));
}

export function PageAgentBar() {
    const { session, product, messages, locale } = useApp();
    const pathname = usePathname();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const [status, setStatus] = useState<string | null>(null);
    const [sketchCtx, setSketchCtx] = useState<SketchCopilotContext | null>(() => getSketchCopilotContext());
    const [pendingConfirm, setPendingConfirm] = useState<FactoryInstructResult | null>(null);

    const page = useMemo(() => pageKeyFromPath(pathname), [pathname]);
    const isSketchCopilot = page === "sketch" && Boolean(sketchCtx?.jobId);
    const enabled = pageAgentEnabled() && session && page !== "assistant";

    useEffect(() => {
        const onCtx = (e: Event) => {
            setSketchCtx((e as CustomEvent<SketchCopilotContext | null>).detail ?? null);
        };
        window.addEventListener(SKETCH_CONTEXT_EVENT, onCtx);
        return () => window.removeEventListener(SKETCH_CONTEXT_EVENT, onCtx);
    }, []);

    const navigate = useCallback(
        (path: string) => {
            router.push(path);
        },
        [router],
    );

    const runSketchInstruct = useCallback(
        async (instruction: string, confirm = false) => {
            if (!session || !sketchCtx?.jobId) return;
            setBusy(true);
            setStatus(null);
            setPendingConfirm(null);
            const opts = { token: session.token, product, locale };
            try {
                const result = await instructFactoryJob(opts, sketchCtx.jobId, instruction, confirm);
                if (isInstructResult(result) && result.status === "confirm_required") {
                    setPendingConfirm(result);
                    setStatus((locale === "ja" ? result.message_ja : result.message_en) ?? null);
                    return;
                }
                if (isInstructResult(result)) {
                    setStatus((locale === "ja" ? result.message_ja : result.message_en) ?? result.status);
                    return;
                }
                const job = result as FactoryJob;
                notifySketchJobUpdated();
                setStatus(
                    locale === "ja"
                        ? messages.factorySketchCopilotApplied
                        : messages.factorySketchCopilotApplied,
                );
                if (job.status === "ready") setInput("");
            } catch (err) {
                const body = err as FactoryInstructResult;
                setStatus(
                    locale === "ja"
                        ? body.message_ja || messages.factoryUploadFailed
                        : body.message_en || (err instanceof Error ? err.message : messages.factoryUploadFailed),
                );
            } finally {
                setBusy(false);
            }
        },
        [session, sketchCtx?.jobId, product, locale, messages],
    );

    const runDomAgent = useCallback(async () => {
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

    const run = useCallback(async () => {
        if (isSketchCopilot) {
            toggleAssistantDock();
            await runSketchInstruct(input.trim(), false);
        } else {
            await runDomAgent();
        }
    }, [isSketchCopilot, input, runSketchInstruct, runDomAgent]);

    const openPanel = () => {
        setOpen(true);
        if (isSketchCopilot) toggleAssistantDock();
    };

    if (!enabled) return null;

    const title = isSketchCopilot ? messages.factorySketchCopilotTitle : messages.pageAgentTitle;
    const hint = isSketchCopilot ? messages.factorySketchCopilotHint : messages.pageAgentHint;
    const placeholder = isSketchCopilot
        ? messages.factorySketchCopilotPlaceholder
        : messages.pageAgentPlaceholder;

    return (
        <div className="page-agent-bar" data-page-agent-ignore>
            {!open ? (
                <button
                    type="button"
                    className="page-agent-bar-toggle shinrai-btn shinrai-btn-ghost"
                    aria-expanded={false}
                    onClick={openPanel}
                >
                    {messages.pageAgentToggle}
                </button>
            ) : (
                <div className="page-agent-bar-panel shinrai-card" role="region" aria-label={title}>
                    <div className="page-agent-bar-header">
                        <span className="font-display text-sm font-semibold">{title}</span>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2 py-1 text-xs"
                            aria-label={messages.close}
                            onClick={() => setOpen(false)}
                        >
                            ×
                        </button>
                    </div>
                    <p className="page-agent-bar-hint text-xs text-[var(--color-muted)]">{hint}</p>
                    {isSketchCopilot && sketchCtx && (
                        <p className="page-agent-bar-sketch-meta text-xs text-[var(--color-muted)]">
                            {messages.factorySketchCopilotJob}: {sketchCtx.jobId.slice(0, 8)}… · {sketchCtx.status}
                        </p>
                    )}
                    <div className="page-agent-bar-row">
                        <input
                            type="text"
                            className="shinrai-input flex-1"
                            placeholder={placeholder}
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
                            disabled={busy || !input.trim() || (isSketchCopilot && !sketchCtx?.jobId)}
                            onClick={() => void run()}
                        >
                            {busy ? messages.pageAgentRunning : messages.pageAgentRun}
                        </button>
                    </div>
                    {pendingConfirm && (
                        <div className="page-agent-bar-confirm flex flex-wrap gap-2 pt-2">
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-primary text-xs"
                                disabled={busy}
                                onClick={() =>
                                    void runSketchInstruct(pendingConfirm.instruction ?? input.trim(), true)
                                }
                            >
                                {messages.factorySketchCopilotConfirm}
                            </button>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost text-xs"
                                disabled={busy}
                                onClick={() => {
                                    setPendingConfirm(null);
                                    setStatus(null);
                                }}
                            >
                                {messages.cancel}
                            </button>
                        </div>
                    )}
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

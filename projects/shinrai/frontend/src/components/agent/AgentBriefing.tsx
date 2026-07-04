"use client";

/**
 * AgentBriefing — the cockpit's "genius pulse" (DESIGN-LANGUAGE §1):
 * What is mine · What needs me · What can the agent do — one glance, one tap.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { dockAsk, type DockSuggestion } from "@/components/dock/AssistantDock";
import { NavIconAssistant } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";

export interface BriefingSignal {
    count: number;
    label: string;
    onClick?: () => void;
}

interface AgentBriefingProps {
    page: string;
    status: string;
    signals?: BriefingSignal[];
    actions: DockSuggestion[];
    loading?: boolean;
}

export function AgentBriefing({
    page,
    status,
    signals = [],
    actions,
    loading,
}: AgentBriefingProps) {
    const { messages } = useApp();

    if (loading) {
        return (
            <div
                className="shinrai-card shinrai-card-interactive mb-4 flex items-center gap-3 px-4 py-3.5"
                aria-busy="true"
                aria-label={messages.agentLabel}
            >
                <div className="shinrai-skeleton h-5 w-5 shrink-0 rounded-full" />
                <div className="shinrai-skeleton h-4 max-w-md flex-1" />
            </div>
        );
    }

    return (
        <div className="shinrai-card shinrai-card-interactive mb-4 flex flex-wrap items-center gap-x-4 gap-y-2.5 px-4 py-3.5">
            <div className="flex min-w-0 flex-1 items-start gap-2.5 sm:items-center">
                <NavIconAssistant className="mt-0.5 h-5 w-5 shrink-0 text-[var(--accent)] opacity-80 sm:mt-0" />
                <p className="min-w-0 text-sm leading-snug">
                    <span className="font-medium text-[var(--fg)]">{messages.agentLabel}</span>
                    <span className="text-[var(--color-muted)]"> · {status}</span>
                </p>
            </div>
            {signals.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                    {signals.map((s) => (
                        <button
                            key={s.label}
                            type="button"
                            className={`shinrai-badge shinrai-badge-accent ${s.onClick ? "cursor-pointer transition hover:brightness-95" : ""}`}
                            onClick={s.onClick}
                            disabled={!s.onClick}
                        >
                            {s.count > 0 ? `${s.count} ` : ""}
                            {s.label}
                        </button>
                    ))}
                </div>
            )}
            {actions.length > 0 && (
                <div className="flex w-full flex-wrap gap-1.5 sm:w-auto stagger-in">
                    {actions.slice(0, 3).map((a, i) => (
                        <button
                            key={a.label}
                            type="button"
                            className={
                                i === 0
                                    ? "shinrai-btn shinrai-btn-primary px-2.5 py-1 text-xs"
                                    : "shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-xs"
                            }
                            onClick={() => dockAsk(page, a.prompt)}
                        >
                            ✦ {a.label}
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}

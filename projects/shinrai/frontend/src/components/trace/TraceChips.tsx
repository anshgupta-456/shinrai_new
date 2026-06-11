"use client";

/**
 * TraceChips — MemoriesChip + ToolCallRow + honest-disclosure notices.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Context-transparency surfaces for the agent trace (P8·7 slice 1).
 */
import { useApp } from "@/lib/app-context";
import type { ToolRow, TraceTurn } from "./AgentThread";

export function MemoriesChip({ memories }: { memories: NonNullable<TraceTurn["memories"]> }) {
    const { messages } = useApp();
    if (memories.count === 0) return null;
    return (
        <details className="inline-block">
            <summary className="cursor-pointer rounded-full bg-[color-mix(in_srgb,var(--color-gold)_12%,transparent)] px-2 py-0.5 text-xs text-[var(--color-gold)]">
                {messages.memoriesUsed.replace("{n}", String(memories.count))}
            </summary>
            {memories.items && memories.items.length > 0 && (
                <ul className="mt-1 space-y-0.5 text-xs text-[var(--color-muted)]">
                    {memories.items.map((m, i) => (
                        <li key={i} className="truncate">
                            {m.kind}: {m.preview}
                        </li>
                    ))}
                </ul>
            )}
        </details>
    );
}

export function ToolCallRows({ tools }: { tools: ToolRow[] }) {
    const { messages } = useApp();
    if (tools.length === 0) return null;
    return (
        <ul className="space-y-1">
            {tools.map((t) => (
                <li
                    key={t.tool_id}
                    className="flex items-center gap-2 rounded-lg border border-[var(--line)] px-2 py-1 text-xs text-[var(--color-muted)]"
                >
                    <span aria-hidden>
                        {t.state === "running" ? "⚙" : t.state === "done" ? "✓" : "✕"}
                    </span>
                    <span className="font-medium text-[var(--fg)]">{t.name}</span>
                    <span className="min-w-0 flex-1 truncate">
                        {t.state === "running" ? messages.toolRunning : (t.note ?? messages.toolDone)}
                    </span>
                    {typeof t.elapsed_ms === "number" && (
                        <span className="tabular shrink-0">{(t.elapsed_ms / 1000).toFixed(1)}s</span>
                    )}
                </li>
            ))}
        </ul>
    );
}

export function TurnNotices({ notices }: { notices: string[] }) {
    const { messages } = useApp();
    if (notices.length === 0) return null;
    const label = (n: string) =>
        n === "model_fallback"
            ? messages.answeredWithFallback
            : n === "compacted"
              ? messages.contextCompacted
              : messages.budgetExceeded;
    return (
        <p className="text-xs text-[var(--color-muted)] italic">
            {[...new Set(notices)].map(label).join(" · ")}
        </p>
    );
}

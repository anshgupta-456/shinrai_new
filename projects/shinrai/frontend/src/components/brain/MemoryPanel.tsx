"use client";

/**
 * MemoryPanel — "what the assistant remembers about you" (memory v2 / M-A).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Read-only, inspectable view of the durable per-(tenant × product) semantic
 * facts the assistant has learned. ns-gated server-side (the facts come from
 * the verified principal, never a body), so a corp fact is never visible from
 * an edu session. Best-effort: any failure collapses the panel silently — it is
 * additive context, never load-bearing.
 */
import { useApp } from "@/lib/app-context";
import { listMemoryFacts, type MemoryFact } from "@/lib/coreClient";
import { useEffect, useState } from "react";

export function MemoryPanel() {
    const { session, product, messages } = useApp();
    const [facts, setFacts] = useState<MemoryFact[] | null>(null);

    useEffect(() => {
        if (!session) return;
        let cancelled = false;
        listMemoryFacts({ token: session.token, product })
            .then((f) => {
                if (!cancelled) setFacts(f);
            })
            .catch(() => {
                if (!cancelled) setFacts(null);
            });
        return () => {
            cancelled = true;
        };
        // token + product are the only inputs (both primitives — no render loop).
    }, [session, product]);

    // Collapse entirely when memory is unavailable (grounding off / brain down).
    if (facts === null) return null;

    return (
        <section className="glass-panel rounded-2xl p-4 md:p-5">
            <div className="mb-1 flex items-center gap-2">
                <span aria-hidden className="text-base">🧠</span>
                <h2 className="font-display text-sm font-semibold">{messages.memoryPanelTitle}</h2>
                {facts.length > 0 && (
                    <span className="tabular ml-auto text-xs text-[var(--color-muted)]">{facts.length}</span>
                )}
            </div>
            <p className="mb-3 text-xs text-[var(--color-muted)]">{messages.memoryPanelHint}</p>
            {facts.length === 0 ? (
                <p className="py-2 text-sm text-[var(--color-muted)]">{messages.memoryPanelEmpty}</p>
            ) : (
                <ul className="space-y-2">
                    {facts.map((f) => (
                        <li
                            key={f.fact_id}
                            className="shinrai-card flex items-start gap-2 p-3 text-sm"
                        >
                            <span aria-hidden className="mt-0.5 text-[var(--accent)]">•</span>
                            <span className="min-w-0 flex-1">{f.content}</span>
                        </li>
                    ))}
                </ul>
            )}
        </section>
    );
}

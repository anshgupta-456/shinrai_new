"use client";

import type { PlanStep } from "@core-events";
import { useApp } from "@/lib/app-context";
import { personaLabel } from "@/lib/i18n";

interface PlanWindowProps {
    steps: PlanStep[];
}

export function PlanWindow({ steps }: PlanWindowProps) {
    const { locale, messages } = useApp();
    if (steps.length === 0) return null;

    return (
        <details className="shinrai-card mb-4 overflow-hidden" open>
            <summary className="cursor-pointer px-4 py-3 font-display text-sm font-semibold marker:content-none [&::-webkit-details-marker]:hidden">
                {messages.plan}
                <span className="ml-2 text-xs font-normal text-[var(--color-muted)]">({steps.length})</span>
            </summary>
            <ol className="space-y-2 border-t border-[var(--line)] px-4 py-3">
                {steps.map((step, index) => (
                    <li
                        key={step.id || `step-${index}`}
                        className={`flex items-start gap-3 rounded-lg border px-3 py-2 text-sm ${
                            step.status === "active"
                                ? "border-[var(--accent)]"
                                : "border-[var(--line)]"
                        }`}
                    >
                        <span className="mt-0.5 text-xs uppercase text-[var(--color-muted)]">
                            {step.status}
                        </span>
                        <div>
                            <p>{step.label}</p>
                            <p className="text-xs text-[var(--color-muted)]">
                                {personaLabel(locale, step.persona)}
                            </p>
                        </div>
                    </li>
                ))}
            </ol>
        </details>
    );
}

interface HandoverBannerProps {
    from: string;
    to: string;
    reason?: string;
}

export function HandoverBanner({ from, to, reason }: HandoverBannerProps) {
    const { locale, messages } = useApp();
    return (
        <div className="handover-banner mb-4 rounded-lg border border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_10%,transparent)] px-4 py-3 text-sm">
            <span className="font-medium">{messages.handover}: </span>
            {personaLabel(locale, from)} → {personaLabel(locale, to)}
            {reason && <p className="mt-1 text-[var(--color-muted)]">{reason}</p>}
        </div>
    );
}

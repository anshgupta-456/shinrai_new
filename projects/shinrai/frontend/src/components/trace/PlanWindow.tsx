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
        <div className="shinrai-card mb-4 p-4">
            <h3 className="font-display mb-3 text-sm font-semibold">{messages.plan}</h3>
            <ol className="space-y-2">
                {steps.map((step) => (
                    <li
                        key={step.id}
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
        </div>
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

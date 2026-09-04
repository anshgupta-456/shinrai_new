"use client";

/**
 * EducationCockpitBar — DESIGN-LANGUAGE §1 in ONE row.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { dockAsk, type DockSuggestion } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { BookOpen, ClipboardCheck, Sparkles } from "lucide-react";

export interface CockpitStat {
    label: string;
    value: number;
    /** `accent` marks the number this page exists to move. */
    tone?: "default" | "accent";
}

export interface CockpitAttention {
    count: number;
    label: string;
    /** Element to scroll to and focus — the seal section on both Education pages. */
    targetId: string;
}

interface EducationCockpitBarProps {
    page: string;
    stats: CockpitStat[];
    attention?: CockpitAttention;
    actions: DockSuggestion[];
    loading?: boolean;
}

function jumpTo(targetId: string): void {
    const el = document.getElementById(targetId);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
    el.focus({ preventScroll: true });
}

function pageGlyph(page: string) {
    if (page === "exams") return BookOpen;
    return ClipboardCheck;
}

export function EducationCockpitBar({
    page,
    stats,
    attention,
    actions,
    loading,
}: EducationCockpitBarProps) {
    const { messages, locale } = useApp();
    const needs = attention && attention.count > 0 ? attention : null;
    const PageIcon = pageGlyph(page);

    if (loading) {
        return (
            <div
                className="edu-cockpit-bar shrink-0"
                aria-busy="true"
                aria-label={messages.agentLabel}
            >
                <div className="edu-cockpit-stats">
                    {stats.map((s) => (
                        <div key={s.label} className="edu-cockpit-stat-tile edu-cockpit-stat-tile--skeleton">
                            <span className="shinrai-skeleton edu-cockpit-stat-skeleton-value" />
                            <span className="shinrai-skeleton edu-cockpit-stat-skeleton-label" />
                        </div>
                    ))}
                </div>
            </div>
        );
    }

    return (
        <div className="edu-cockpit-bar shrink-0">
            <div className="edu-cockpit-bar-leading" aria-hidden="true">
                <span className="edu-cockpit-page-icon">
                    <PageIcon className="h-4 w-4" strokeWidth={1.75} />
                </span>
            </div>

            <div className="edu-cockpit-stats" role="group" aria-label={messages.agentLabel}>
                {stats.map((s) => (
                    <div
                        key={s.label}
                        className={`edu-cockpit-stat-tile${
                            s.tone === "accent" ? " edu-cockpit-stat-tile--accent" : ""
                        }`}
                    >
                        <span className="edu-cockpit-stat-value tabular">{s.value}</span>
                        <span className="edu-cockpit-stat-label">{s.label}</span>
                    </div>
                ))}
            </div>

            {needs && (
                <button
                    type="button"
                    className="edu-cockpit-attention"
                    onClick={() => jumpTo(needs.targetId)}
                >
                    <span className="edu-cockpit-attention-dot" aria-hidden="true" />
                    <span className="edu-cockpit-attention-count tabular">{needs.count}</span>
                    <span className="edu-cockpit-attention-label">{needs.label}</span>
                    <span className="edu-cockpit-attention-arrow" aria-hidden="true">
                        ↓
                    </span>
                </button>
            )}

            {actions.length > 0 && (
                <div
                    className="edu-cockpit-actions"
                    role="group"
                    aria-label={locale === "ja" ? "アシスタントの操作" : "Assistant actions"}
                >
                    {actions.slice(0, 3).map((a, i) => (
                        <button
                            key={a.label}
                            type="button"
                            className={`edu-cockpit-action${i === 0 ? " edu-cockpit-action--primary" : ""}`}
                            onClick={() => dockAsk(page, a.prompt)}
                        >
                            <Sparkles className="edu-cockpit-action-icon" aria-hidden="true" />
                            {a.label}
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}

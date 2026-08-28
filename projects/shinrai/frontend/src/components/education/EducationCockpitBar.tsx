"use client";

/**
 * EducationCockpitBar — DESIGN-LANGUAGE §1 in ONE row.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Grading and Exams each used to stack four blocks above the work: PageHeader,
 * AgentBriefing, PageCommandCenter, WorkflowRail. The page's own comment put it
 * at "~660px before the panes even start", and the fix at the time was to make
 * the whole page scroll — which is what §5b says never to do, and which pushed
 * the seal card, the moat's entire point, below the fold on a laptop.
 *
 * The deeper problem was not height, it was repetition: all four blocks were
 * rendering the SAME two numbers. Submission count appeared as briefing prose,
 * as a command-centre tile, and as a workflow step. Pending count appeared three
 * times more. A teacher read the same fact three ways and still had to scroll to
 * act on it.
 *
 * So this is one bar that answers §1's three questions exactly once:
 *
 *   what is mine   → `stats`, live counts, quiet
 *   what needs me  → `attention`, present ONLY when it is true, and it is a
 *                    button that puts you on the seal card
 *   what can the   → `actions`, which open the page dock with a prompt
 *   genius do
 *
 * The workflow rail is gone rather than moved. Founder doctrine on Factory —
 * "treat users as professionals: no duplicate step rails, no onboarding-style
 * workflow banners" — is not a Factory-only rule, and a teacher who has graded
 * one class does not need "Upload → Draft → Seal → Record" narrated on every
 * visit. The state IS the rail: a count of zero says upload, a count above zero
 * says seal.
 */
import { dockAsk, type DockSuggestion } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";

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

/**
 * Scroll the seal section into view AND move focus there.
 *
 * Scrolling alone was the old briefing's behaviour and it left keyboard and
 * screen-reader users behind: the viewport moved, the tab order did not. The
 * section carries `tabIndex={-1}` so it can receive focus without joining the
 * tab sequence.
 */
function jumpTo(targetId: string): void {
    const el = document.getElementById(targetId);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "start" });
    el.focus({ preventScroll: true });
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

    if (loading) {
        return (
            <div
                className="edu-cockpit-bar shrink-0"
                aria-busy="true"
                aria-label={messages.agentLabel}
            >
                <div className="edu-cockpit-stats">
                    {stats.map((s) => (
                        <div key={s.label} className="edu-cockpit-stat">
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
            <div className="edu-cockpit-stats" role="group" aria-label={messages.agentLabel}>
                {stats.map((s) => (
                    <div
                        key={s.label}
                        className={`edu-cockpit-stat${s.tone === "accent" ? " edu-cockpit-stat--accent" : ""}`}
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
                            <span aria-hidden="true">✦</span> {a.label}
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import {
    FACTORY_AGENTS,
    FACTORY_DEMO_CASES,
    FACTORY_WORKFLOW_STAGES,
    factoryAgentStatusLabel,
    factoryPageText,
    factoryStageIndex,
    factoryText,
    type FactoryWorkflowStageId,
} from "@/lib/factoryWorkflow";
import { productPath } from "@/lib/product-routes";

export function FactoryStageRail({
    active,
    locale,
    compact = false,
}: {
    active: FactoryWorkflowStageId;
    locale: string;
    compact?: boolean;
}) {
    const activeIndex = factoryStageIndex(active);
    return (
        <ol className={`factory-flow-rail ${compact ? "factory-flow-rail-compact" : ""}`}>
            {FACTORY_WORKFLOW_STAGES.map((stage, index) => {
                const href = productPath("factory", stage.segment);
                const current = stage.id === active;
                const completed = index < activeIndex;
                return (
                    <li key={stage.id} className="factory-flow-rail-item">
                        <Link
                            href={href}
                            aria-current={current ? "page" : undefined}
                            className={`factory-flow-step ${current ? "factory-flow-step-current" : ""} ${
                                completed ? "factory-flow-step-complete" : ""
                            }`}
                        >
                            <span className="factory-flow-step-index tabular">{index + 1}</span>
                            <span className="factory-flow-step-copy">
                                <span className="factory-flow-step-label">
                                    {factoryText(locale, compact ? stage.shortLabel : stage.label)}
                                </span>
                                {!compact && (
                                    <span className="factory-flow-step-detail">
                                        {factoryText(locale, stage.detail)}
                                    </span>
                                )}
                            </span>
                        </Link>
                    </li>
                );
            })}
        </ol>
    );
}

export function FactorySidebarFlow({
    locale,
    pathname,
}: {
    locale: string;
    pathname: string;
}) {
    return (
        <div className="factory-sidebar-flow" aria-label={factoryPageText(locale, "workflow", "sidebarFlowTitle")}>
            <p className="factory-sidebar-flow-title">{factoryPageText(locale, "workflow", "sidebarFlowTitle")}</p>
            <div className="factory-sidebar-flow-list">
                {FACTORY_WORKFLOW_STAGES.map((stage, index) => {
                    const href = productPath("factory", stage.segment);
                    const active = pathname === href || pathname.startsWith(`${href}/`);
                    return (
                        <Link
                            key={stage.id}
                            href={href}
                            className={`factory-sidebar-flow-link ${active ? "factory-sidebar-flow-link-active" : ""}`}
                        >
                            <span className="factory-sidebar-flow-number tabular">{index + 1}</span>
                            <span className="factory-sidebar-flow-label">
                                {factoryText(locale, stage.shortLabel)}
                            </span>
                        </Link>
                    );
                })}
            </div>
        </div>
    );
}

export function FactoryAgentRoster({
    active,
    locale,
}: {
    active: FactoryWorkflowStageId;
    locale: string;
}) {
    return (
        <section className="factory-agent-roster" aria-label={factoryPageText(locale, "workflow", "agentsKicker")}>
            <div className="factory-agent-roster-header">
                <p className="factory-section-kicker">{factoryPageText(locale, "workflow", "agentsKicker")}</p>
                <p>{factoryPageText(locale, "workflow", "agentsSubtitle")}</p>
            </div>
            <div className="factory-agent-grid">
                {FACTORY_AGENTS.map((agent) => (
                    <article
                        key={agent.id}
                        className={`factory-agent-card ${agent.stage === active ? "factory-agent-card-active" : ""}`}
                    >
                        <div className="factory-agent-card-top">
                            <span className={`factory-agent-status factory-agent-status-${agent.status}`}>
                                {factoryAgentStatusLabel(locale, agent.status)}
                            </span>
                            <span className="factory-agent-stage">
                                {factoryText(
                                    locale,
                                    FACTORY_WORKFLOW_STAGES.find((s) => s.id === agent.stage)?.shortLabel ?? {
                                        en: agent.stage,
                                        ja: agent.stage,
                                    },
                                )}
                            </span>
                        </div>
                        <h3>{factoryText(locale, agent.name)}</h3>
                        <p className="factory-agent-role">{factoryText(locale, agent.role)}</p>
                        <p className="factory-agent-responsibility">
                            {factoryText(locale, agent.responsibility)}
                        </p>
                    </article>
                ))}
            </div>
        </section>
    );
}

export function FactoryWorkflowBanner({
    active,
    locale,
    title,
    subtitle,
    metrics = [],
    actions,
}: {
    active: FactoryWorkflowStageId;
    locale: string;
    title: string;
    subtitle: string;
    metrics?: Array<{ label: string; value: string; tone?: "ready" | "waiting" | "attention" }>;
    actions?: ReactNode;
}) {
    return (
        <section className="factory-workflow-banner">
            <div className="factory-workflow-banner-main">
                <p className="factory-section-kicker">SHINRAI FACTORY</p>
                <h2>{title}</h2>
                <p>{subtitle}</p>
                {actions && <div className="factory-workflow-actions">{actions}</div>}
            </div>
            <div className="factory-workflow-banner-side">
                <FactoryStageRail active={active} locale={locale} compact />
                {metrics.length > 0 && (
                    <div className="factory-metric-strip">
                        {metrics.map((metric) => (
                            <div
                                key={`${metric.label}-${metric.value}`}
                                className={`factory-metric factory-metric-${metric.tone ?? "ready"}`}
                            >
                                <span>{metric.label}</span>
                                <strong>{metric.value}</strong>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </section>
    );
}

export function FactoryCaseBoard({
    locale,
    active,
    threadCount = 0,
}: {
    locale: string;
    active: FactoryWorkflowStageId;
    threadCount?: number;
}) {
    const cases = threadCount > 0
        ? FACTORY_DEMO_CASES.map((c, index) =>
              index === 0
                  ? {
                        ...c,
                        files: Math.max(c.files, threadCount),
                        attention: {
                            en: factoryPageText("en", "workflow", threadCount === 1 ? "drawingEmailsWaiting" : "drawingEmailsWaitingPlural", {
                                count: String(threadCount),
                            }),
                            ja: factoryPageText("ja", "workflow", threadCount === 1 ? "drawingEmailsWaiting" : "drawingEmailsWaitingPlural", {
                                count: String(threadCount),
                            }),
                        },
                    }
                  : c,
          )
        : FACTORY_DEMO_CASES;

    return (
        <section className="factory-case-board" aria-label={factoryPageText(locale, "workflow", "caseBoardTitle")}>
            <div className="factory-case-board-header">
                <div>
                    <p className="factory-section-kicker">{factoryPageText(locale, "workflow", "caseBoardKicker")}</p>
                    <h2>{factoryPageText(locale, "workflow", "caseBoardTitle")}</h2>
                </div>
                <Link className="shinrai-btn shinrai-btn-ghost" href={productPath("factory", "files")}>
                    {factoryPageText(locale, "workflow", "openCaseFiles")}
                </Link>
            </div>
            <div className="factory-case-grid">
                {cases.map((item) => {
                    const selected = item.status === active;
                    return (
                        <article
                            key={item.id}
                            className={`factory-case-card ${selected ? "factory-case-card-active" : ""}`}
                        >
                            <div className="factory-case-card-top">
                                <span className={`factory-tier factory-tier-${item.tier}`}>{item.tier}</span>
                                <span className="tabular">{item.id}</span>
                            </div>
                            <h3>{factoryText(locale, item.title)}</h3>
                            <p className="factory-case-customer">{factoryText(locale, item.customer)}</p>
                            <div className="factory-case-meta">
                                <span>
                                    {factoryPageText(locale, "workflow", "dueLabel")} {item.due}
                                </span>
                                <span>
                                    {item.files} {factoryPageText(locale, "workflow", "filesLabel")}
                                </span>
                            </div>
                            <p className="factory-case-attention">{factoryText(locale, item.attention)}</p>
                        </article>
                    );
                })}
            </div>
        </section>
    );
}

export function FactoryWorkflowSurface({
    children,
    aside,
}: {
    children: ReactNode;
    aside?: ReactNode;
}) {
    return (
        <div className={`factory-workflow-surface ${aside ? "factory-workflow-surface-with-aside" : ""}`}>
            <main className="factory-workflow-main">{children}</main>
            {aside && <aside className="factory-workflow-aside">{aside}</aside>}
        </div>
    );
}

export function useFactoryActiveStage(): FactoryWorkflowStageId | null {
    const pathname = usePathname();
    const hit = FACTORY_WORKFLOW_STAGES.find((stage) => {
        const href = productPath("factory", stage.segment);
        return pathname === href || pathname.startsWith(`${href}/`);
    });
    return hit?.id ?? null;
}

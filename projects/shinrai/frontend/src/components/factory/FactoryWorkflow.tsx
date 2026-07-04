"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import {
    FACTORY_WORKFLOW_STAGES,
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
    caseId,
}: {
    active: FactoryWorkflowStageId;
    locale: string;
    compact?: boolean;
    caseId?: string | null;
}) {
    const activeIndex = factoryStageIndex(active);
    return (
        <ol className={`factory-flow-rail ${compact ? "factory-flow-rail-compact" : ""}`}>
            {FACTORY_WORKFLOW_STAGES.map((stage, index) => {
                const baseHref =
                    caseId && stage.segment === "cases"
                        ? productPath("factory", `cases/${encodeURIComponent(caseId)}`)
                        : productPath("factory", stage.segment);
                const href =
                    caseId && ["email", "files", "sketch", "quotes", "approvals"].includes(stage.segment)
                        ? `${baseHref}?case=${encodeURIComponent(caseId)}`
                        : baseHref;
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

export function FactoryWorkflowBanner({
    active,
    locale,
    title,
    kicker,
    metrics = [],
    actions,
    caseId,
}: {
    active: FactoryWorkflowStageId;
    locale: string;
    title: string;
    kicker?: string;
    metrics?: Array<{ label: string; value: string; tone?: "ready" | "waiting" | "attention" }>;
    actions?: ReactNode;
    caseId?: string | null;
}) {
    const stageLabel = FACTORY_WORKFLOW_STAGES.find((s) => s.id === active);
    const resolvedKicker =
        kicker ??
        (stageLabel
            ? factoryText(locale, stageLabel.shortLabel)
            : factoryPageText(locale, "workflow", "sidebarFlowTitle"));

    return (
        <section className="factory-workflow-banner shinrai-card">
            <div className="factory-workflow-banner-main">
                <p className="factory-section-kicker">{resolvedKicker}</p>
                <h2 className="factory-workflow-banner-title">{title}</h2>
                {actions && <div className="factory-workflow-actions">{actions}</div>}
            </div>
            <div className="factory-workflow-banner-side">
                <FactoryStageRail active={active} locale={locale} compact caseId={caseId} />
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

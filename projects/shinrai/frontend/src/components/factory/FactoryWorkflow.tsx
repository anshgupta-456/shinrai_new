"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import {
    FACTORY_WORKFLOW_STAGES,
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

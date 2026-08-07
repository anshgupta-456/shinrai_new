/**
 * Brain Reports — deterministic markdown summaries / citation reports / export.
 */

import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import { listKnowledge, citationsFromGrounding, gbrainGround } from "./gbrainRuntime.ts";
import { buildBrainMemory } from "./memory.ts";
import { buildKnowledgeGraph } from "./graph.ts";
import type { BrainCitation, BrainReport } from "./types.ts";

const reports = new Map<string, BrainReport[]>();

export async function buildBrainReport(input: {
    tenant: string;
    product: Product;
    kind: BrainReport["kind"];
    query?: string | null;
    knowledge_id?: string | null;
}): Promise<{ ok: boolean; report: BrainReport | null; error?: string }> {
    const mem = await buildBrainMemory(
        input.tenant,
        input.product,
        input.knowledge_id || null,
        input.query,
    );
    const items = listKnowledge({ limit: 100 });
    let citations: BrainCitation[] = [];
    if (input.query) {
        const g = await gbrainGround(input.tenant, input.product, input.query);
        citations = citationsFromGrounding(g);
    }
    const graph = buildKnowledgeGraph({
        seed_id: input.knowledge_id,
        citations,
    });

    const title =
        input.kind === "citation"
            ? `Citation Report — ${input.query || "brain"}`
            : input.kind === "project"
              ? `Project Summary — ${input.product}`
              : input.kind === "workspace"
                ? `Workspace Summary — ${input.product}`
                : input.kind === "cross_project"
                  ? `Cross-project Summary`
                  : `Knowledge Summary — ${input.product}`;

    const lines: string[] = [`# ${title}`, "", `Product: \`${input.product}\``, ""];

    if (input.kind === "citation") {
        lines.push("## Citations", "");
        if (!citations.length) lines.push("_No citations (brain unavailable or empty)._", "");
        for (const c of citations) {
            lines.push(
                `- **[${c.ref}]** ${c.title} (\`${c.document_id}\` p.${c.page_start})`,
                `  > ${c.quote.slice(0, 200)}`,
            );
        }
        lines.push("");
    } else {
        lines.push("## Knowledge", "");
        lines.push(`- Items: ${items.length}`);
        lines.push(`- Documents: ${mem.related_documents.length}`);
        lines.push(`- Meetings: ${mem.related_meetings.length}`);
        lines.push(`- Factory reports: ${mem.related_engineering_reports.length}`);
        lines.push(`- Conversations: ${mem.related_conversations.length}`);
        lines.push("");
        lines.push("## Context", "");
        for (const [k, v] of Object.entries(mem.workspace_context)) {
            lines.push(`- ${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`);
        }
        lines.push("");
        if (input.kind === "cross_project" || input.kind === "workspace") {
            lines.push("## Graph (read-only)", "");
            lines.push(`- Nodes: ${graph.nodes.length}`);
            lines.push(`- Edges: ${graph.edges.length}`);
            for (const e of graph.edges.slice(0, 20)) {
                lines.push(`- ${e.from_id} —${e.relation}→ ${e.to_id}`);
            }
            lines.push("");
        }
        if (citations.length) {
            lines.push("## Citations", "");
            for (const c of citations.slice(0, 12)) {
                lines.push(`- [${c.ref}] ${c.title}`);
            }
            lines.push("");
        }
    }

    const report: BrainReport = {
        report_id: `br_${randomUUID().slice(0, 10)}`,
        kind: input.kind,
        title,
        markdown: lines.join("\n"),
        created_at: new Date().toISOString(),
    };
    const key = input.knowledge_id || input.product;
    const list = reports.get(key) || [];
    list.unshift(report);
    reports.set(key, list.slice(0, 40));
    return { ok: true, report };
}

export function listBrainReports(key: string): BrainReport[] {
    return [...(reports.get(key) || [])];
}

export function _resetBrainReportsForTests(): void {
    reports.clear();
}

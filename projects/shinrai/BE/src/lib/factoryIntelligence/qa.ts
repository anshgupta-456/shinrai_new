/**
 * Engineering QA — deterministic findings from verify_report / clarify / readiness.
 * Never runs verify kernels; only reads Factory Runtime snapshots.
 */

import { randomUUID } from "node:crypto";
import { getJobSnapshot } from "./factoryRuntime.ts";
import type { QaFinding } from "./types.ts";

export function runFactoryQa(jobId: string): { ok: boolean; findings: QaFinding[]; error?: string } {
    const job = getJobSnapshot(jobId);
    if (!job) return { ok: false, findings: [], error: "job_not_found" };
    const findings: QaFinding[] = [];

    if (job.readiness === "draft") {
        findings.push(finding("readiness", "info", "Job readiness is draft", "readiness"));
    }
    if (job.readiness === "review_required") {
        findings.push(
            finding("readiness", "warn", "Review required before quote-ready", "readiness"),
        );
    }
    if (job.quote_ready) {
        findings.push(finding("readiness", "info", "Quote-ready gate passed", "readiness"));
    }

    for (const c of job.clarify) {
        const msg = String(c.message || c.prompt || c.id || "clarify");
        findings.push(finding("clarify", "warn", msg, "clarify"));
    }

    for (const err of job.errors) {
        findings.push(finding("verify", "error", err, "errors"));
    }

    const vr = job.verify_report || {};
    const problems = Array.isArray(vr.problems)
        ? vr.problems
        : Array.isArray(vr.issues)
          ? vr.issues
          : [];
    for (const p of problems) {
        if (typeof p === "string") {
            findings.push(finding("verify", "warn", p, "verify_report"));
        } else if (p && typeof p === "object") {
            const o = p as Record<string, unknown>;
            findings.push(
                finding(
                    categorize(String(o.category || o.kind || "verify")),
                    severityOf(String(o.severity || o.level || "warn")),
                    String(o.message || o.text || JSON.stringify(o)).slice(0, 400),
                    "verify_report",
                ),
            );
        }
    }

    if (typeof vr.ok === "boolean" && vr.ok === false) {
        findings.push(finding("verify", "error", "verify_report.ok=false", "verify_report"));
    }

    // Dimension / tolerance / standards cues from IR summary only (no geometry).
    if (job.ir_summary.hole_count === 0 && job.ir_summary.feature_count > 0) {
        findings.push(
            finding("dimension", "info", "No hole features counted in IR summary", "ir_summary"),
        );
    }
    if (job.ir_summary.entity_count === 0) {
        findings.push(finding("dimension", "warn", "IR summary has zero entities", "ir_summary"));
    }

    const notes = Array.isArray(vr.notes) ? vr.notes : [];
    for (const n of notes) {
        findings.push(finding("note", "info", String(n).slice(0, 400), "verify_report.notes"));
    }

    return { ok: true, findings };
}

function finding(
    category: QaFinding["category"],
    severity: QaFinding["severity"],
    message: string,
    source: string,
): QaFinding {
    return {
        finding_id: `qa_${randomUUID().slice(0, 8)}`,
        category,
        severity,
        message,
        source,
    };
}

function categorize(raw: string): QaFinding["category"] {
    const s = raw.toLowerCase();
    if (s.includes("tol")) return "tolerance";
    if (s.includes("dim")) return "dimension";
    if (s.includes("std") || s.includes("standard")) return "standard";
    if (s.includes("note")) return "note";
    if (s.includes("clar")) return "clarify";
    return "verify";
}

function severityOf(raw: string): QaFinding["severity"] {
    const s = raw.toLowerCase();
    if (s.includes("err") || s === "error" || s === "high") return "error";
    if (s.includes("warn") || s === "medium") return "warn";
    return "info";
}

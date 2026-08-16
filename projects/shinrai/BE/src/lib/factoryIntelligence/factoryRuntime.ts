/**
 * Factory Runtime bridge — consume cases + job snapshots only.
 * Never calls Spark/SIL. Never runs CAD/OCR/geometry kernels.
 * Job snapshots may be seeded (tests) or hydrated from Factory Runtime JSON.
 */

import { randomUUID } from "node:crypto";
import type { Product } from "../product.ts";
import {
    listFactoryCases,
    getFactoryCase,
    type FactoryCaseSummary,
    type FactoryCaseDetail,
} from "../factoryCases.ts";
import type { FactoryAnnotation, JobSnapshot } from "./types.ts";

/** In-process job snapshots (seeded by FI / tests; production may upsert after proxy read). */
const jobs = new Map<string, JobSnapshot>();
const annotations = new Map<string, FactoryAnnotation[]>();

export function upsertJobSnapshot(snap: JobSnapshot): JobSnapshot {
    jobs.set(snap.job_id, snap);
    return snap;
}

export function getJobSnapshot(jobId: string | null | undefined): JobSnapshot | null {
    if (!jobId) return null;
    return jobs.get(jobId) || null;
}

export function listJobSnapshots(): JobSnapshot[] {
    return [...jobs.values()];
}

/**
 * Normalize a Factory Runtime job JSON into a JobSnapshot (no CAD parsing).
 */
export function jobSnapshotFromRuntimeJson(raw: Record<string, unknown>): JobSnapshot {
    const jobId = String(raw.id || raw.job_id || "");
    const ir = (raw.ir && typeof raw.ir === "object" ? raw.ir : {}) as Record<string, unknown>;
    const entities = Array.isArray(ir.entities) ? ir.entities : [];
    const features = Array.isArray(ir.features) ? ir.features : [];
    const holes = features.filter((f) => {
        const o = f as Record<string, unknown>;
        return String(o.kind || o.type || "").toLowerCase().includes("hole");
    });
    const clarify = Array.isArray(raw.clarify)
        ? (raw.clarify as Array<Record<string, unknown>>)
        : [];
    const errors = Array.isArray(raw.errors)
        ? raw.errors.map(String)
        : typeof raw.error === "string"
          ? [raw.error]
          : [];
    const verify =
        raw.verify_report && typeof raw.verify_report === "object"
            ? (raw.verify_report as Record<string, unknown>)
            : null;
    const prior = jobs.get(jobId);
    const revision =
        typeof ir.revision === "string"
            ? ir.revision
            : typeof raw.revision === "string"
              ? raw.revision
              : prior?.ir_summary.revision || null;

    const revisions = [...(prior?.revisions || [])];
    if (revision && !revisions.some((r) => r.revision === revision)) {
        revisions.push({ revision, at: new Date().toISOString(), note: "runtime hydrate" });
    }

    const history = [...(prior?.pipeline_history || [])];
    const status = String(raw.status || "unknown");
    history.push({ stage: status, at: new Date().toISOString(), detail: "hydrate" });

    return upsertJobSnapshot({
        job_id: jobId,
        status,
        readiness: String(raw.readiness || "draft"),
        quote_ready: raw.quote_ready === true || raw.readiness === "quote_ready",
        verify_report: verify,
        clarify,
        errors,
        ir_summary: {
            entity_count: entities.length,
            feature_count: features.length,
            hole_count: holes.length,
            revision,
            title: typeof ir.title === "string" ? ir.title : typeof raw.title === "string" ? raw.title : null,
        },
        artifact_state:
            raw.artifact_state && typeof raw.artifact_state === "object"
                ? (raw.artifact_state as Record<string, unknown>)
                : null,
        pipeline_history: history.slice(-40),
        revisions: revisions.slice(-20),
        annotations: annotations.get(jobId) || prior?.annotations || [],
        updated_at: new Date().toISOString(),
    });
}

export function listCases(tenantId: string, product: Product, limit = 100): FactoryCaseSummary[] {
    try {
        return listFactoryCases(tenantId, product, limit);
    } catch {
        return [];
    }
}

export function getCase(
    tenantId: string,
    product: Product,
    caseId: string,
): FactoryCaseDetail | null {
    try {
        return getFactoryCase(tenantId, product, caseId);
    } catch {
        return null;
    }
}

export function addAnnotation(
    jobId: string,
    input: { kind: FactoryAnnotation["kind"]; text: string; meta?: Record<string, unknown> },
): FactoryAnnotation {
    const a: FactoryAnnotation = {
        annotation_id: `ann_${randomUUID().slice(0, 8)}`,
        job_id: jobId,
        kind: input.kind,
        text: String(input.text || "").slice(0, 2000),
        created_at: new Date().toISOString(),
        meta: input.meta,
    };
    const list = annotations.get(jobId) || [];
    list.unshift(a);
    annotations.set(jobId, list.slice(0, 200));
    const snap = jobs.get(jobId);
    if (snap) {
        snap.annotations = [...(annotations.get(jobId) || [])];
        jobs.set(jobId, snap);
    }
    return a;
}

export function listAnnotations(jobId: string): FactoryAnnotation[] {
    return [...(annotations.get(jobId) || [])];
}

export function recordRevision(
    jobId: string,
    revision: string,
    note?: string,
): JobSnapshot | null {
    const snap = jobs.get(jobId);
    if (!snap) return null;
    snap.revisions = [
        ...snap.revisions.filter((r) => r.revision !== revision),
        { revision, at: new Date().toISOString(), note },
    ];
    snap.ir_summary = { ...snap.ir_summary, revision };
    snap.updated_at = new Date().toISOString();
    jobs.set(jobId, snap);
    return snap;
}

export function _resetFactoryRuntimeBridgeForTests(): void {
    jobs.clear();
    annotations.clear();
}

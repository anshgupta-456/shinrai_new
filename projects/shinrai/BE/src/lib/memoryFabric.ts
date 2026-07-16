/**
 * memoryFabric.ts — reusable, on-prem durable-memory lifecycle.
 *
 * The Fabric does not create facts from free-form model output. `memory.ts`
 * already extracts bounded key facts from a source chat. This layer records
 * provenance, mirrors those exact candidates to GBrain, and retains lifecycle
 * state so a standalone product can reuse the contract through its own adapter
 * without sharing the Core data plane.
 */
import { createHash } from "node:crypto";
import type { MemoryObservationRow } from "../types/shinraiDb.d.ts";
import type { Product } from "./product.ts";
import { remember } from "./gbrainClient.ts";
import { enqueueMemoryWork } from "./memoryQueue.ts";
import { listAllMemoryObservationNamespaces, openNs } from "./nsDb.ts";

const BATCH_SIZE = 20;
const DEFAULT_SWEEP_MS = 30 * 60_000;
let timer: ReturnType<typeof setInterval> | null = null;

function observationId(content: string): string {
    const key = content.trim().normalize("NFKC").toLocaleLowerCase("en-US");
    return `mem:${createHash("sha256").update(key).digest("hex").slice(0, 40)}`;
}

export function captureMemoryObservations(
    tenant: string,
    product: Product,
    facts: Array<{ content: string; source_ref?: string }>,
): MemoryObservationRow[] {
    const h = openNs(tenant, product);
    const unique = new Map<string, { content: string; source_ref?: string }>();
    for (const fact of facts) {
        const content = (fact.content ?? "").trim().slice(0, 600);
        if (!content) continue;
        unique.set(observationId(content), { content, source_ref: fact.source_ref });
        if (unique.size >= 64) break;
    }
    return [...unique.entries()].map(([id, fact]) =>
        h.upsertMemoryObservation({ observation_id: id, content: fact.content, source_ref: fact.source_ref }),
    );
}

/** Exact source-preserving promotion. Model inference has already happened at
 * summary extraction time, so this lane cannot synthesize a new memory claim. */
export async function consolidateMemoryFabric(
    tenant: string,
    product: Product,
): Promise<{ pending: number; consolidated: number; state: "idle" | "deferred" | "complete" }> {
    const h = openNs(tenant, product);
    const pending = h.listMemoryObservations("pending", BATCH_SIZE);
    if (!pending.length) return { pending: 0, consolidated: 0, state: "idle" };
    const mirrored = await remember(
        tenant,
        product,
        pending.map((row) => ({ content: row.content, source_ref: row.source_ref, fact_id: row.observation_id })),
    );
    if (!mirrored) return { pending: pending.length, consolidated: 0, state: "deferred" };
    return {
        pending: pending.length,
        consolidated: h.markMemoryObservationsConsolidated(pending.map((row) => row.observation_id)),
        state: "complete",
    };
}

export function scheduleMemoryConsolidation(tenant: string, product: Product): void {
    enqueueMemoryWork(async () => {
        await consolidateMemoryFabric(tenant, product);
    });
}

export async function runMemoryFabricMaintenance(): Promise<void> {
    for (const ns of listAllMemoryObservationNamespaces()) {
        await consolidateMemoryFabric(ns.tenant_id, ns.product);
    }
}

/** Start exactly one retry sweep per BE process. `unref` permits clean test and
 * controlled process shutdown. */
export function startMemoryFabricMaintenance(): void {
    if (timer !== null) return;
    const configured = Number(process.env.SHINRAI_MEMORY_FABRIC_SWEEP_MS);
    const ms = Number.isFinite(configured)
        ? Math.max(60_000, Math.min(configured, 24 * 60 * 60_000))
        : DEFAULT_SWEEP_MS;
    timer = setInterval(() => scheduleMemoryMaintenance(), ms);
    timer.unref();
    scheduleMemoryMaintenance();
}

function scheduleMemoryMaintenance(): void {
    enqueueMemoryWork(runMemoryFabricMaintenance);
}

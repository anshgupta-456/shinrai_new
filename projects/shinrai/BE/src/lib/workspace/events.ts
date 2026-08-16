/**
 * WR-1 Workspace Event Bus — per-workspace ordered seq + SSE fanout.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Uses ShinraiEvent protocol (additive workspace_* types) and the same SSE
 * framing as Core (`data: <json>\n\n`). Seq is owned per workspace (not per socket).
 */
import { randomUUID } from "node:crypto";
import type { Response } from "express";
import type Database from "better-sqlite3";
import { assertShinraiEvent } from "../../../../events/protocol.ts";
import { getDb, getFactoryDb } from "../../db/shinraiDb.ts";
import type { Product } from "../product.ts";
import { ensureWorkspaceStore } from "./registry.ts";
import type { WorkspaceEventType } from "./types.ts";

function planeDb(product: Product): Database.Database {
    const plane = product === "factory" ? getFactoryDb() : getDb();
    return (plane as unknown as { db: Database.Database }).db;
}

type Subscriber = {
    res: Response;
    closed: boolean;
};

type BusKey = string;

function keyOf(tenantId: string, product: string, workspaceId: string): BusKey {
    return `${tenantId}\0${product}\0${workspaceId}`;
}

const subscribers = new Map<BusKey, Set<Subscriber>>();
/** Best-effort recent buffer for reconnect (at-least-once; brief §10.3). */
const recentBuffers = new Map<BusKey, Array<Record<string, unknown>>>();
const BUFFER_CAP = 256;

const SSE_HEADERS: Record<string, string> = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-store, no-transform",
    Connection: "keep-alive",
    "X-Accel-Buffering": "no",
};

function nextSeq(tenantId: string, product: Product, workspaceId: string): number {
    ensureWorkspaceStore(product);
    const db = planeDb(product);
    const tx = db.transaction(() => {
        db.prepare(
            `INSERT INTO wr_event_seq (workspace_id, tenant_id, product, next_seq)
             VALUES (?, ?, ?, 0)
             ON CONFLICT(tenant_id, product, workspace_id) DO NOTHING`,
        ).run(workspaceId, tenantId, product);
        const row = db
            .prepare(
                `SELECT next_seq FROM wr_event_seq
                 WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
            )
            .get(tenantId, product, workspaceId) as { next_seq: number };
        const seq = Number(row.next_seq);
        db.prepare(
            `UPDATE wr_event_seq SET next_seq = next_seq + 1
             WHERE tenant_id = ? AND product = ? AND workspace_id = ?`,
        ).run(tenantId, product, workspaceId);
        return seq;
    });
    return tx();
}

function writeFrame(res: Response, frame: Record<string, unknown>): void {
    assertShinraiEvent(frame);
    res.write(`data: ${JSON.stringify(frame)}\n\n`);
}

export interface WorkspaceEventBus {
    emit(
        tenantId: string,
        product: Product,
        workspaceId: string,
        type: WorkspaceEventType,
        payload?: Record<string, unknown>,
    ): Record<string, unknown>;
    subscribe(
        tenantId: string,
        product: Product,
        workspaceId: string,
        res: Response,
        opts?: { afterSeq?: number },
    ): void;
}

class InProcessWorkspaceEventBus implements WorkspaceEventBus {
    emit(
        tenantId: string,
        product: Product,
        workspaceId: string,
        type: WorkspaceEventType,
        payload: Record<string, unknown> = {},
    ): Record<string, unknown> {
        const seq = nextSeq(tenantId, product, workspaceId);
        const frame: Record<string, unknown> = {
            type,
            workspace_id: workspaceId,
            event_id: `wevt_${randomUUID().replace(/-/g, "").slice(0, 20)}`,
            seq,
            ts: new Date().toISOString(),
            ...payload,
        };
        assertShinraiEvent(frame);

        const key = keyOf(tenantId, product, workspaceId);
        const buf = recentBuffers.get(key) ?? [];
        buf.push(frame);
        while (buf.length > BUFFER_CAP) buf.shift();
        recentBuffers.set(key, buf);

        const subs = subscribers.get(key);
        if (subs) {
            for (const sub of [...subs]) {
                if (sub.closed) {
                    subs.delete(sub);
                    continue;
                }
                try {
                    writeFrame(sub.res, frame);
                } catch {
                    sub.closed = true;
                    subs.delete(sub);
                }
            }
        }
        return frame;
    }

    subscribe(
        tenantId: string,
        product: Product,
        workspaceId: string,
        res: Response,
        opts: { afterSeq?: number } = {},
    ): void {
        res.writeHead(200, SSE_HEADERS);
        (res as unknown as { flushHeaders?: () => void }).flushHeaders?.();

        const key = keyOf(tenantId, product, workspaceId);
        const sub: Subscriber = { res, closed: false };
        let set = subscribers.get(key);
        if (!set) {
            set = new Set();
            subscribers.set(key, set);
        }
        set.add(sub);

        const after = opts.afterSeq ?? -1;
        const buf = recentBuffers.get(key) ?? [];
        for (const frame of buf) {
            const seq = typeof frame.seq === "number" ? frame.seq : -1;
            if (seq > after) {
                try {
                    writeFrame(res, frame);
                } catch {
                    sub.closed = true;
                    set.delete(sub);
                    return;
                }
            }
        }

        const onClose = (): void => {
            sub.closed = true;
            set?.delete(sub);
        };
        (res as unknown as { on?: (e: string, cb: () => void) => void }).on?.("close", onClose);
    }
}

let busSingleton: WorkspaceEventBus | null = null;

export function getWorkspaceEventBus(): WorkspaceEventBus {
    if (!busSingleton) busSingleton = new InProcessWorkspaceEventBus();
    return busSingleton;
}

export function _resetWorkspaceEventsForTests(): void {
    busSingleton = null;
    subscribers.clear();
    recentBuffers.clear();
}

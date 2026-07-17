/**
 * connectors/registry.ts — the plug-in point + the FAIL-SAFE boundary (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Registering a connector here is the ONLY step needed to make it visible to
 * Home, Brain and the Briefing — no Assistant change, no caller change.
 *
 * FAIL-SAFE CONTRACT (the reason this module exists)
 * Everything crosses this boundary through `safeStatus` / `safeSignals`, which
 * NEVER throw and NEVER reject. A dead Gmail token, a GitHub outage or an
 * expired PAT degrades to `sync.state:"error"` + zero signals — the Briefing
 * simply omits that source, and Assistant/Home/Brain keep working. One
 * connector can never take another (or a page) down.
 */
import { gcalConnector } from "./gcal.ts";
import { githubConnector } from "./github.ts";
import { gmailConnector } from "./gmail.ts";
import {
    disconnectedStatus,
    type Connector,
    type ConnectorContext,
    type ConnectorId,
    type ConnectorStatus,
    type NormalizedSignal,
} from "./types.ts";

/** The registry. Add a connector module + one line — nothing above changes. */
const CONNECTORS: Connector[] = [gmailConnector, gcalConnector, githubConnector];

export function listConnectors(): Connector[] {
    return CONNECTORS;
}

export function getConnector(id: ConnectorId): Connector | undefined {
    return CONNECTORS.find((c) => c.id === id);
}

/** Keep upstream failure text human + bounded; never leak a stack or a secret. */
function reason(err: unknown): string {
    const raw = err instanceof Error ? err.message : String(err);
    return raw.replace(/\s+/g, " ").slice(0, 160);
}

/** status() that cannot throw — an error becomes an honest error status. */
export async function safeStatus(c: Connector, ctx: ConnectorContext): Promise<ConnectorStatus> {
    try {
        return await c.status(ctx);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[connectors] ${c.id} status failed (isolated):`, reason(err));
        const base = disconnectedStatus(c.id, c.name, c.capabilities);
        return { ...base, sync: { state: "error", last_sync: null, detail: reason(err) } };
    }
}

/** signals() that cannot throw — an error becomes zero signals (source omitted). */
export async function safeSignals(c: Connector, ctx: ConnectorContext): Promise<NormalizedSignal[]> {
    try {
        return await c.signals(ctx);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[connectors] ${c.id} signals failed (isolated):`, reason(err));
        return [];
    }
}

/** Every connector's status, in parallel. Never rejects. */
export async function allStatuses(ctx: ConnectorContext): Promise<ConnectorStatus[]> {
    return Promise.all(CONNECTORS.map((c) => safeStatus(c, ctx)));
}

/**
 * Every connected connector's signals, in parallel, flattened. Never rejects.
 * Disconnected connectors are skipped without an external call.
 */
export async function allSignals(
    ctx: ConnectorContext,
): Promise<{ signals: NormalizedSignal[]; statuses: ConnectorStatus[] }> {
    const statuses = await allStatuses(ctx);
    const connected = CONNECTORS.filter(
        (c) => statuses.find((s) => s.id === c.id)?.connected === true,
    );
    const batches = await Promise.all(connected.map((c) => safeSignals(c, ctx)));
    return { signals: batches.flat(), statuses };
}

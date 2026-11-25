/**
 * connectors/types.ts — the connector framework contract (A2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * WHY THIS EXISTS
 * Gmail/Calendar/GitHub each speak a different API. Everything above this layer
 * (Assistant · Home · Brain · Briefing) must speak ONE representation, so a new
 * connector plugs in without touching Assistant logic. Connector-specific code
 * lives ONLY in the connector modules; nothing above imports `google/gmail.ts`
 * or a GitHub URL.
 *
 * INVARIANTS THIS LAYER UPHOLDS
 *  - Separation: every call is ns-scoped by (tenant, product) — never a body field.
 *  - Security: a ConnectorStatus carries an ACCOUNT LABEL and SCOPE NAMES only.
 *    Tokens never appear in this type, never reach the LLM, and never leave the
 *    deployment. Credentials live encrypted at rest (google/tokenStore.ts).
 *  - On-prem: connectors may call the user-authorized external API to RETRIEVE
 *    data; inference stays local. Retrieved data never leaves the deployment.
 *  - Fail-safe: a connector that errors reports `sync.state:"error"` and yields
 *    ZERO signals. It must never throw into a caller (see registry.ts).
 *  - Honesty: signals describe only what the source actually returned. Nothing
 *    here infers or embellishes — that is the Briefing's contract too.
 */
import type { Product } from "../product.ts";

/** Stable ids. Adding a connector = adding an id + a module; no Assistant change. */
export type ConnectorId = "gmail" | "google_calendar" | "github";

/** What a connector can do, for capability-gating UI without provider checks. */
export type ConnectorCapability =
    | "read_email"
    | "read_calendar"
    | "read_repos"
    | "triage"
    | "briefing";

export type SyncState = "never" | "idle" | "syncing" | "error";

/**
 * The ONLY connector fact surface. Deliberately credential-free:
 * `account` is a human label (address / login), `permissions` are scope NAMES.
 */
export interface ConnectorStatus {
    id: ConnectorId;
    name: string;
    connected: boolean;
    /** Human label of the linked account (email / login). Never a credential. */
    account: string | null;
    /** Granted scope names — display + least-privilege review. Never secrets. */
    permissions: string[];
    capabilities: ConnectorCapability[];
    /** The account is stored but its login no longer works (revoked or expired): only reconnecting fixes it. */
    needs_reconnect?: boolean;
    sync: {
        state: SyncState;
        /** ISO timestamp of the last successful read, or null. */
        last_sync: string | null;
        /** Human-readable reason when state==="error" (never a stack/secret). */
        detail?: string;
    };
}

/** What a normalized fact can be. Add a kind → Briefing renders it; no plumbing. */
export type SignalKind =
    | "email_needs_reply"
    | "email_waiting_on"
    | "meeting_today"
    | "pr_review_requested"
    | "issue_assigned";

/**
 * ONE normalized fact from ONE connector. Every field is something the source
 * actually returned — there is no inferred/derived commentary here.
 */
export interface NormalizedSignal {
    source: ConnectorId;
    kind: SignalKind;
    /** Stable per-source id (thread id, event id, PR node id). */
    id: string;
    /** Short human label (subject, event title, PR title). */
    title: string;
    /** Optional extra fact (sender, repo, attendee count). */
    detail?: string;
    /** ISO time this fact is anchored to (meeting start, PR updated). */
    at?: string;
    /** Deep link back to the source, when the source gives one. */
    url?: string;
}

/** ns scope for every connector call. */
export interface ConnectorContext {
    tenant: string;
    product: Product;
    /** Bound the external read; connectors must respect it. */
    limit?: number;
}

/**
 * The plug-in contract. A connector NEVER throws to callers — the registry
 * wraps it — but implementations should still fail fast internally so the
 * registry can record an honest `sync.state:"error"`.
 */
export interface Connector {
    id: ConnectorId;
    name: string;
    capabilities: ConnectorCapability[];
    /** Connection + sync + account + permissions. Cheap; no bulk fetch. */
    status(ctx: ConnectorContext): Promise<ConnectorStatus>;
    /** Normalized facts. `[]` when not connected — never a throw, never a guess. */
    signals(ctx: ConnectorContext): Promise<NormalizedSignal[]>;
}

/**
 * A briefing line. DETERMINISTIC: composed from counted signals via fixed
 * bilingual templates — no model call, so it cannot hallucinate.
 * `sources` + `evidence` are what make each line auditable ("the Assistant
 * knows which sources contributed to each statement").
 */
export interface BriefingItem {
    id: string;
    kind: SignalKind;
    /** Fixed templates; chrome follows UI locale (never auto-translated content). */
    text: { en: string; ja: string };
    /** Which connectors produced this line. */
    sources: ConnectorId[];
    /** How many signals back it. */
    count: number;
    /** Earliest anchor time among the backing signals (e.g. next meeting). */
    at?: string;
    /** The exact signals behind the line — the grounding audit trail. */
    evidence: { id: string; title: string; url?: string }[];
}

/** A disconnected connector's status — the honest default, never a fake "ok". */
export function disconnectedStatus(
    id: ConnectorId,
    name: string,
    capabilities: ConnectorCapability[],
): ConnectorStatus {
    return {
        id,
        name,
        connected: false,
        account: null,
        permissions: [],
        capabilities,
        sync: { state: "never", last_sync: null },
    };
}

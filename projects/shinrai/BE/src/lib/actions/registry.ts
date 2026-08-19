/**
 * actions/registry.ts — extractor plug-in point + FAIL-SAFE boundary (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Mirrors connectors/registry.ts deliberately: the same isolation guarantee, one
 * layer up. Registering an extractor here is the ONLY step needed to make a new
 * connector's work appear in Assistant, Home, Brain and the Email page.
 *
 * FAIL-SAFE CONTRACT
 * Every extractor crosses this boundary through `safeCollect`, which never throws
 * and never rejects. A GitHub outage, an expired PAT or a corrupt calendar row
 * yields ZERO Actions from that source and leaves every other source — and every
 * surface — working. `failures` is reported alongside the Actions so the UI can
 * say WHY a source is missing instead of silently pretending it had no work.
 */
import { calendarActionExtractor } from "./extractors/calendar.ts";
import { emailActionExtractor } from "./extractors/email.ts";
import { githubActionExtractor } from "./extractors/github.ts";
import type { ActionCandidate, ActionExtractor, ExtractContext } from "./types.ts";
import type { ConnectorId } from "../connectors/types.ts";

/** Add an extractor module + one line here. Nothing downstream changes. */
const EXTRACTORS: ActionExtractor[] = [
    emailActionExtractor,
    calendarActionExtractor,
    githubActionExtractor,
];

export function listActionExtractors(): ActionExtractor[] {
    return EXTRACTORS;
}

/** Bounded, secret-free failure text. Never a stack, never a token. */
function reason(err: unknown): string {
    const raw = err instanceof Error ? err.message : String(err);
    return raw.replace(/\s+/g, " ").slice(0, 160);
}

export interface CollectFailure {
    connector: ConnectorId;
    detail: string;
}

/** collect() that cannot throw — an error becomes zero candidates + a record. */
export async function safeCollect(
    extractor: ActionExtractor,
    ctx: ExtractContext,
): Promise<{ candidates: ActionCandidate[]; failure: CollectFailure | null }> {
    try {
        return { candidates: await extractor.collect(ctx), failure: null };
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[actions] ${extractor.connector} collect failed (isolated):`, reason(err));
        return {
            candidates: [],
            failure: { connector: extractor.connector, detail: reason(err) },
        };
    }
}

/**
 * Collect from every registered extractor in parallel. Never rejects.
 * One failing connector cannot delay or break the others.
 */
export async function collectAll(
    ctx: ExtractContext,
): Promise<{ candidates: ActionCandidate[]; failures: CollectFailure[] }> {
    const results = await Promise.all(EXTRACTORS.map((e) => safeCollect(e, ctx)));
    return {
        candidates: results.flatMap((r) => r.candidates),
        failures: results.map((r) => r.failure).filter((f): f is CollectFailure => f !== null),
    };
}

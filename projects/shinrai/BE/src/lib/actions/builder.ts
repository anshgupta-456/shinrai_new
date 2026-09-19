/**
 * actions/builder.ts — candidate → Action. THE single construction path (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Every Action in SHINRAI is built here, whatever connector it came from. That
 * is what stops Email, Calendar and GitHub from growing three slightly different
 * notions of "priority" or "deadline". Add a rule here → every connector and
 * every surface gets it.
 *
 * CONSTRUCTION RULES (enforced, not requested)
 *  - No evidence → no Action. `buildAction` returns null rather than emit an
 *    unprovable suggestion.
 *  - `deadline` is copied from a STATED date or left null. Nothing infers one.
 *  - `status` is always "suggested". This layer cannot create accepted work;
 *    only a human transition (service.ts) can.
 *  - `id` is the stable `actionKey`, so re-running extraction is idempotent:
 *    the same source object yields the same id and merges instead of duplicating.
 */
import {
    computePriority,
    detectDeadline,
    detectIntent,
} from "./extract.ts";
import {
    CONFIDENCE,
    QUOTE_CAP,
    actionKey,
    type Action,
    type ActionCandidate,
    type ActionEvidence,
    type ExtractContext,
} from "./types.ts";

/** Trim a quote to the cap without cutting mid-word where avoidable. */
function cap(quote: string): string {
    const q = quote.replace(/\s+/g, " ").trim();
    if (q.length <= QUOTE_CAP) return q;
    const cut = q.slice(0, QUOTE_CAP);
    const space = cut.lastIndexOf(" ");
    return `${space > QUOTE_CAP * 0.6 ? cut.slice(0, space) : cut}…`;
}

/**
 * Build the Action a candidate implies, or null when it implies none.
 *
 * Structural candidates (a PR that literally requested your review, an event you
 * are invited to) skip text analysis entirely — the source already stated the
 * work, so matching prose would only add a way to be wrong.
 */
export function buildAction(candidate: ActionCandidate, ctx: ExtractContext): Action | null {
    if (candidate.evidence.length === 0) return null; // unprovable → never surfaced

    const now = ctx.nowIso;
    const text = candidate.text ?? "";

    let action_type: Action["action_type"];
    let reasoning: string;
    let confidence: number;
    const evidence: ActionEvidence[] = candidate.evidence.map((e) => ({
        ...e,
        ...(e.quote ? { quote: cap(e.quote) } : {}),
    }));

    if (candidate.structural) {
        action_type = candidate.structural.action_type;
        reasoning = candidate.structural.reasoning;
        confidence = CONFIDENCE.structural;
    } else {
        const intent = detectIntent(text);
        if (intent === null) return null; // asks for nothing — the common case
        action_type = intent.action_type;
        reasoning = intent.reasoning;
        confidence = CONFIDENCE.explicit;
        // The matched sentence IS the proof. Attach it to the first evidence ref
        // so the UI can quote the exact words that produced this Action.
        const primary = evidence[0];
        if (primary && !primary.quote) primary.quote = cap(intent.quote);
    }

    // A stated deadline enriches a structural candidate too ("review this PR
    // before Friday" in the body), but a connector-supplied one wins: it is a
    // real field from the source system, not a phrase we parsed.
    const detected = detectDeadline(text, now);
    const deadline =
        candidate.structural?.deadline !== undefined && candidate.structural.deadline !== null
            ? candidate.structural.deadline
            : (detected?.iso ?? null);

    if (detected && !candidate.structural?.deadline) {
        evidence.push({
            kind: "deadline_phrase",
            ref: candidate.source_reference.id,
            quote: cap(detected.quote),
        });
        reasoning += `; a deadline is stated in the text`;
    }

    const computed = computePriority(text, deadline, now);
    const priority = candidate.structural?.priority ?? computed.priority;

    const id = actionKey(candidate.connector, candidate.source_reference, action_type);

    return {
        id,
        // Source titles are USER CONTENT — carried verbatim, never translated and
        // never rewritten by a model. Surfaces localize the verb from action_type.
        title: (candidate.title || "(untitled)").slice(0, 300),
        description: cap(evidence[0]?.quote ?? candidate.text ?? "").slice(0, 500),
        action_type,
        source: candidate.source,
        source_connector: candidate.connector,
        source_reference: candidate.source_reference,
        owner: candidate.owner,
        assignee: candidate.owner,
        priority,
        deadline,
        created_at: now,
        updated_at: now,
        status: "suggested",
        confidence,
        evidence,
        reasoning: `${reasoning} (${computed.reason})`.slice(0, 400),
        suggested_by: "deterministic",
        accepted_by: null,
        completed_at: null,
    };
}

/** Build Actions for a batch of candidates, dropping those that imply no work. */
export function buildActions(candidates: ActionCandidate[], ctx: ExtractContext): Action[] {
    const out: Action[] = [];
    for (const c of candidates) {
        const a = buildAction(c, ctx);
        if (a) out.push(a);
    }
    return out;
}

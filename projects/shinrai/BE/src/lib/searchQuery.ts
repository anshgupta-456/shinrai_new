/**
 * searchQuery.ts — the texts an inbox search asks for. Pure.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The inbox search matches its text as written (a substring of the sender, snippet or body). A model writes
 * alternatives the way it would for a web search — `a | b`, `a OR b` — and that whole string matched nothing. Live
 * 2026-11-26: a project chat searched `not selected | not shortlisted | didn't move forward | no longer considering`,
 * found nothing, and answered that no company had rejected the user. Each alternative is now searched on its own,
 * still as written; a query without alternatives is unchanged.
 */

/** At most this many alternatives are searched for one query. */
export const MAX_ALTERNATIVES = 6;

/** The alternatives in `q`, each trimmed and unquoted, case-insensitively once each; `[q]` when there are none. */
export function searchAlternatives(q: string): string[] {
    const whole = q.trim();
    const out: string[] = [];
    for (const raw of whole.split(/\s*\|\s*|\s+OR\s+/)) {
        const alt = raw.trim().replace(/^["'“”‘’]+|["'“”‘’]+$/g, "").trim();
        if (alt.length < 2 || out.some((o) => o.toLowerCase() === alt.toLowerCase())) continue;
        out.push(alt);
        if (out.length === MAX_ALTERNATIVES) break;
    }
    return out.length ? out : whole ? [whole] : [];
}

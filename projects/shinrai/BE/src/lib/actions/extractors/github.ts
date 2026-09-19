/**
 * actions/extractors/github.ts — GitHub → ActionCandidate (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This extractor deliberately consumes `githubConnector.signals()` rather than
 * calling the GitHub API itself. Two reasons, both structural:
 *   1. SECURITY — the encrypted PAT is decrypted ONLY inside connectors/github.ts.
 *      No credential ever reaches the Action layer, so no credential can ever
 *      reach a prompt, a log or a route response.
 *   2. ONE NORMALIZATION — the connector already turned GitHub's shape into
 *      NormalizedSignal. Re-querying here would be a second, drifting mapping.
 *
 * GitHub work is purely STRUCTURAL: "review requested from @me" and "issue
 * assigned to @me" are assertions GitHub itself makes. There is no prose to
 * interpret, so no model call is justified and none is made.
 */
import { githubConnector } from "../../connectors/github.ts";
import { openNs } from "../../nsDb.ts";
import type { Product } from "../../product.ts";
import type { ActionCandidate, ActionExtractor, ExtractContext } from "../types.ts";

export const githubActionExtractor: ActionExtractor = {
    connector: "github",

    async collect(ctx: ExtractContext): Promise<ActionCandidate[]> {
        const account = openNs(ctx.tenant, ctx.product as Product).getGithubAccount();
        if (!account) return [];
        const owner = account.login;

        // The connector owns the credential and the API call. If it throws, the
        // Action registry isolates it (zero GitHub Actions, every other source
        // unaffected) — the same fail-safe contract connectors/registry.ts uses.
        const signals = await githubConnector.signals({
            tenant: ctx.tenant,
            product: ctx.product as Product,
            ...(ctx.limit !== undefined ? { limit: ctx.limit } : {}),
        });

        return signals.map((s): ActionCandidate => {
            const isReview = s.kind === "pr_review_requested";
            return {
                connector: "github",
                source: "GitHub",
                source_reference: {
                    kind: isReview ? "pull_request" : "issue",
                    id: s.id,
                    ...(s.url ? { url: s.url } : {}),
                },
                title: s.title,
                // No body text is fetched: the assertion is the work. Fetching
                // PR descriptions would add API cost for no extraction gain.
                text: "",
                ...(s.at ? { at: s.at } : {}),
                owner,
                evidence: [
                    {
                        kind: isReview ? "pull_request" : "issue",
                        ref: s.id,
                        quote: s.detail ? `${s.detail}: ${s.title}` : s.title,
                        ...(s.url ? { url: s.url } : {}),
                    },
                ],
                structural: {
                    action_type: isReview ? "review" : "complete_task",
                    reasoning: isReview
                        ? "GitHub reports a review was requested from you"
                        : "GitHub reports this issue is assigned to you",
                },
            };
        });
    },
};

/**
 * actions/extractors/email.ts — Gmail → ActionCandidate (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * PERFORMANCE INVARIANT: this reads the SYNCED store only. It makes no Gmail
 * call, so extraction costs nothing in quota and cannot be rate-limited. The
 * sync poller already put the data here; re-reading the API per render would
 * violate "reuse synchronized connector data".
 *
 * SEPARATION OF CONCERNS: bucketing (does this belong in Needs Reply?) stays in
 * lib/google/smartInbox.ts; work extraction (what must I DO?) is decided by the
 * shared engine. This module only decides WHICH threads are worth offering to it
 * and packages their evidence — it contains no extraction rules of its own.
 */
import { openNs } from "../../nsDb.ts";
import type { Product } from "../../product.ts";
import { classifyThread } from "../../google/smartInbox.ts";
import { knownCorrespondents } from "../../google/correspondents.ts";
import { aiOpinionsFor } from "../../google/aiOpinion.ts";
import { hasMailbox, mailboxAddress } from "../../google/mailbox.ts";
import type { ActionCandidate, ActionExtractor, ExtractContext } from "../types.ts";

const BODY_CAP = 4000;

export const emailActionExtractor: ActionExtractor = {
    connector: "gmail",

    async collect(ctx: ExtractContext): Promise<ActionCandidate[]> {
        const h = openNs(ctx.tenant, ctx.product as Product);
        // Gmail OR IMAP: reading only the Google account returned zero candidates for every IMAP mailbox.
        if (!hasMailbox(h)) return []; // not connected → zero candidates, never a throw
        const owner = mailboxAddress(h);

        const threads = h.listInboxThreads(Math.min(ctx.limit ?? 40, 100));
        const opinions = aiOpinionsFor(h, threads.map((t) => t.thread_id));
        const out: ActionCandidate[] = [];

        for (const t of threads) {
            const messages = h.listThreadMessages(t.thread_id);
            const last = messages.at(-1);
            if (!last) continue;

            // Reuse the SAME deterministic classifier the inbox uses. A newsletter
            // or an unattended no-reply blast is not work, and must not become an
            // Action — that would put the inbox's worst false positives into the
            // user's task list, where they cost far more.
            const smart = classifyThread({
                thread: t,
                messages,
                myAddress: owner,
                nowIso: ctx.nowIso,
                correspondents: knownCorrespondents(h, `${ctx.tenant}:${ctx.product}`, owner),
                aiNeedsReply: opinions.get(t.thread_id) ?? null,
            });
            if (smart.buckets.includes("newsletters")) continue;

            const inbound = smart.buckets.includes("needs_reply");
            const awaiting = smart.follow_up !== undefined;
            // Only threads that are actionable at all. `fyi` and `team_updates`
            // are reading material, not work.
            if (!inbound && !awaiting && !smart.buckets.includes("approvals")) continue;

            const text = (last.body_text || last.snippet || t.snippet || "").slice(0, BODY_CAP);

            if (awaiting && smart.follow_up) {
                // A stale outbound ask is STRUCTURAL work: the fact we are waiting
                // is derived from message direction and timestamps, not from prose.
                out.push({
                    connector: "gmail",
                    source: "Gmail",
                    source_reference: { kind: "email_thread", id: t.thread_id },
                    title: t.subject || "(no subject)",
                    text,
                    at: t.last_message_at,
                    owner,
                    counterpart: smart.follow_up.counterpart,
                    evidence: [
                        {
                            kind: "message",
                            ref: last.message_id,
                            quote: (last.body_text || last.snippet || "").slice(0, 300),
                        },
                    ],
                    structural: {
                        action_type: "follow_up",
                        reasoning: `you wrote last and there has been no reply for ${smart.follow_up.days_waiting} days`,
                    },
                });
                continue;
            }

            // Inbound: let the shared engine decide whether the text actually asks
            // for anything. Most mail does not, and returns no Action.
            out.push({
                connector: "gmail",
                source: "Gmail",
                source_reference: { kind: "email_thread", id: t.thread_id },
                title: t.subject || "(no subject)",
                text,
                at: t.last_message_at,
                owner,
                counterpart: last.from_addr,
                evidence: [{ kind: "message", ref: last.message_id }],
            });
        }
        return out;
    },
};

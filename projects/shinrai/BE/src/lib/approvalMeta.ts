/**
 * approvalMeta.ts — advisory metadata on an approval draft, merged not clobbered.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * An approval row's `meta` is the channel for ADVISORY review signals — the
 * self-consistency verdict, the evidence-verification verdict. It is display
 * data for the human at the seal: it never gates, never blocks, never resolves a
 * draft, and it is NOT part of the signed token (the moat payload stays
 * byte-intact and is the only authorization).
 *
 * `setApprovalMeta` REPLACES the column, and more than one background check now
 * writes it, so a bare set means whichever finishes last erases the other. This
 * merges instead. The read-modify-write is ATOMIC in practice because
 * better-sqlite3 is synchronous and there is no `await` between the read and the
 * write — no other JS can interleave on the event loop. Keep it that way: making
 * this function async would reintroduce the lost-update it exists to prevent.
 */

interface MetaHandle {
    getDraft(draftId: string): { meta?: string | null } | null;
    setApprovalMeta(draftId: string, meta: string): number;
}

function currentMeta(h: MetaHandle, draftId: string): Record<string, unknown> {
    let raw: string | null | undefined;
    try {
        raw = h.getDraft(draftId)?.meta;
    } catch {
        return {};
    }
    if (typeof raw !== "string" || raw.trim() === "") return {};
    try {
        const parsed = JSON.parse(raw) as unknown;
        return parsed && typeof parsed === "object" && !Array.isArray(parsed)
            ? (parsed as Record<string, unknown>)
            : {};
    } catch {
        // A meta we cannot parse is not a reason to lose the new signal, but it
        // IS a reason not to pretend we merged — start clean and move on.
        return {};
    }
}

/** Merge `patch` into a draft's advisory meta. Returns rows written (0 = no such draft). */
export function mergeApprovalMeta(
    h: MetaHandle,
    draftId: string,
    patch: Record<string, unknown>,
): number {
    const merged = { ...currentMeta(h, draftId), ...patch };
    return h.setApprovalMeta(draftId, JSON.stringify(merged));
}

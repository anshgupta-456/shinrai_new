"use client";

/**
 * ApprovalsBell — pending-approvals badge in the header (the YouTube bell,
 * SHINRAI-grade: the number is the moat's pending queue). Links to /approvals.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { NavIconBell } from "@/components/ui/NavIcons";
import { listApprovals } from "@/lib/coreClient";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

export function ApprovalsBell() {
    const { session, product, messages } = useApp();
    const [count, setCount] = useState(0);

    const refresh = useCallback(async () => {
        if (!session) return;
        try {
            setCount((await listApprovals({ token: session.token, product }, "pending")).length);
        } catch {
            /* keep last count */
        }
    }, [session, product]);

    useEffect(() => {
        void refresh();
        const t = setInterval(() => void refresh(), 30_000);
        return () => clearInterval(t);
    }, [refresh]);

    return (
        <Link
            href={productPath(product, "approvals")}
            aria-label={`${messages.approvals}${count > 0 ? ` (${count})` : ""}`}
            className={`relative flex h-8 w-8 items-center justify-center rounded-full text-[var(--accent)] transition hover:bg-[color-mix(in_srgb,var(--accent)_12%,transparent)] ${
                count > 0
                    ? "bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] ring-1 ring-[color-mix(in_srgb,var(--accent)_22%,transparent)]"
                    : ""
            }`}
        >
            <NavIconBell className="h-4 w-4" />
            {count > 0 && (
                <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-[var(--accent)] px-1 text-[10px] font-semibold text-white shadow-[var(--shadow-1)]">
                    {count > 9 ? "9+" : count}
                </span>
            )}
        </Link>
    );
}

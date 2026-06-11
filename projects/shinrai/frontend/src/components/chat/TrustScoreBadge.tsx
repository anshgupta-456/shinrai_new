"use client";

/**
 * TrustScoreBadge — citation verification verdict + trust score tooltip.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Completes the citation_verification trust_score surface (protocol field
 * aligned 2026-06-11). 3-stop ramp: success / gold / danger.
 */
import { useApp } from "@/lib/app-context";
import type { CitationVerification } from "@core-events";

export function TrustScoreBadge({
    verdict,
    score,
}: {
    verdict: CitationVerification;
    score?: number;
}) {
    const { messages } = useApp();
    const label =
        verdict === "supported"
            ? messages.verificationSupported
            : verdict === "partial"
              ? messages.verificationPartial
              : messages.verificationUnsupported;
    const color =
        verdict === "supported"
            ? "var(--color-success)"
            : verdict === "partial"
              ? "var(--color-gold)"
              : "var(--color-danger)";
    const pct = typeof score === "number" ? Math.round(score * 100) : null;
    return (
        <span
            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium"
            style={{
                color,
                background: `color-mix(in srgb, ${color} 12%, transparent)`,
            }}
            title={pct === null ? label : `${messages.trustScore}: ${pct}%`}
        >
            {label}
            {pct !== null && <span className="tabular">{pct}%</span>}
        </span>
    );
}

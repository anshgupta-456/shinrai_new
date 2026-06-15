"use client";

/**
 * TrustScoreBadge — citation verification verdict + trust score tooltip.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Completes the citation_verification trust_score surface (protocol field
 * aligned 2026-06-11). 3-stop ramp: success / gold / danger.
 */
import { useApp } from "@/lib/app-context";
import type { CitationVerification } from "@core-events";

const VERDICT_CLASS: Record<CitationVerification, string> = {
    supported: "trust-badge--supported",
    partial: "trust-badge--partial",
    unsupported: "trust-badge--unsupported",
};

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
    const pct = typeof score === "number" ? Math.round(score * 100) : null;
    return (
        <span
            className={`trust-badge ${VERDICT_CLASS[verdict]}`}
            title={pct === null ? label : `${messages.trustScore}: ${pct}%`}
        >
            {label}
            {pct !== null && <span className="trust-score-pct tabular">{pct}%</span>}
        </span>
    );
}

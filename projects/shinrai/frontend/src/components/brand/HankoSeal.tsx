/**
 * HankoSeal — 信 in terracotta. Sanctioned placements (DESIGN-LANGUAGE §4):
 * login 96 · sidebar/dock launcher · approval-stamp 40 · favicon monogram.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Pure inline SVG, zero deps. Slightly irregular double ring + feTurbulence grain.
 */
import { useId } from "react";

export function HankoSeal({
    size = 24,
    stamped = false,
    className = "",
}: {
    size?: number;
    stamped?: boolean;
    className?: string;
}) {
    const filterId = `hanko-grain-${useId().replace(/:/g, "")}`;

    return (
        <svg
            width={size}
            height={size}
            viewBox="0 0 48 48"
            role="img"
            aria-label="信"
            className={`${stamped ? "hanko-stamp " : ""}${className}`.trim()}
            style={{ display: "inline-block", transform: stamped ? undefined : "rotate(-3deg)" }}
        >
            <defs>
                <filter id={filterId} x="0" y="0" width="100%" height="100%">
                    <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" result="n" />
                    <feColorMatrix in="n" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 0.04 0" />
                    <feComposite in2="SourceGraphic" operator="over" />
                </filter>
            </defs>
            <g filter={`url(#${filterId})`}>
                <circle cx="24" cy="24" r="21.5" fill="none" stroke="var(--accent)" strokeWidth="2.4" />
                <circle
                    cx="24.4"
                    cy="23.7"
                    r="20.8"
                    fill="none"
                    stroke="var(--accent)"
                    strokeWidth="0.8"
                    opacity="0.55"
                />
                <text
                    x="24"
                    y="25"
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontFamily='"Zen Old Mincho", serif'
                    fontWeight="700"
                    fontSize="23"
                    fill="var(--accent)"
                >
                    信
                </text>
            </g>
        </svg>
    );
}

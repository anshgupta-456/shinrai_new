"use client";

/**
 * Markdown — real rendered answers (founder UX directive 2026-06-11: no raw
 * markup on screen) with the [n] citation chips preserved as clickable refs.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * react-markdown (MIT) + remark-gfm; renders nothing dangerous (no raw HTML).
 */
import { TrustScoreBadge } from "@/components/chat/TrustScoreBadge";
import { VizBlock } from "@/components/trace/VizBlock";
import { useApp } from "@/lib/app-context";
import type { AnswerCitation, CitationVerification } from "@core-events";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
    Fragment,
    isValidElement,
    useCallback,
    useRef,
    type ReactElement,
    type ReactNode,
} from "react";

/** A fenced ```shinrai-viz block reaches `pre` as a <code className="language-shinrai-viz">.
 *  Pull out its raw JSON text so we can render a chart/table/kpi/timeline instead. */
function vizRawFromPre(children: ReactNode): string | null {
    const child = Array.isArray(children) ? children[0] : children;
    if (!isValidElement(child)) return null;
    const props = (child as ReactElement<{ className?: string; children?: ReactNode }>).props;
    if (!props?.className?.includes("language-shinrai-viz")) return null;
    return String(props.children ?? "");
}

interface MarkdownProps {
    content: string;
    citations: AnswerCitation[];
    verifications?: Record<number, CitationVerification>;
    trustScores?: Record<number, number>;
    activeRef: number | null;
    onCitationClick: (ref: number) => void;
}

function CitationRef({
    refNum,
    known,
    active,
    verification,
    trustScore,
    onCitationClick,
}: {
    refNum: number;
    known: boolean;
    active: boolean;
    verification?: CitationVerification;
    trustScore?: number;
    onCitationClick: (ref: number) => void;
}) {
    const { messages } = useApp();
    const hintId = `citation-trust-${refNum}`;
    const showTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
    const hintRef = useRef<HTMLSpanElement>(null);
    const btnRef = useRef<HTMLButtonElement>(null);

    const setHintVisible = useCallback((visible: boolean) => {
        if (!hintRef.current) return;
        hintRef.current.classList.toggle("is-visible", visible);
        hintRef.current.setAttribute("aria-hidden", visible ? "false" : "true");
        btnRef.current?.setAttribute(
            "aria-describedby",
            visible && verification ? hintId : "",
        );
    }, [hintId, verification]);

    const reveal = () => {
        if (!verification) return;
        if (showTimer.current) clearTimeout(showTimer.current);
        showTimer.current = setTimeout(() => setHintVisible(true), 200);
    };

    const hide = () => {
        if (showTimer.current) clearTimeout(showTimer.current);
        setHintVisible(false);
    };

    return (
        <span className="citation-ref-wrap">
            <button
                ref={btnRef}
                type="button"
                className={`citation-ref ${active ? "citation-ref--active" : ""}`}
                aria-label={messages.citationN.replace("{n}", String(refNum))}
                disabled={!known}
                onClick={() => known && onCitationClick(refNum)}
                onMouseEnter={reveal}
                onMouseLeave={hide}
                onFocus={reveal}
                onBlur={hide}
                onKeyDown={(e) => {
                    if ((e.key === "Enter" || e.key === " ") && known) {
                        e.preventDefault();
                        onCitationClick(refNum);
                    }
                }}
            >
                [{refNum}]
            </button>
            {verification && (
                <span
                    ref={hintRef}
                    id={hintId}
                    className="citation-trust-hint"
                    role="tooltip"
                    aria-hidden="true"
                >
                    <TrustScoreBadge verdict={verification} score={trustScore} />
                </span>
            )}
        </span>
    );
}

// A marker is ONE bracket carrying one or more comma-separated refs. The model
// writes "[1, 2]" as readily as "[1][2]"; a single-ref pattern left the grouped
// form as dead plain text — visibly a citation, not clickable, no TRUST hint.
// Keep in lockstep with the BE verifier (BE/src/lib/citationLadder.ts).
const REF_MARKER_SRC = /\[\d+(?:\s*,\s*\d+)*\]/.source;
const REF_MARKER_SPLIT_RE = new RegExp(`(${REF_MARKER_SRC})`, "g");
const REF_MARKER_ONLY_RE = new RegExp(`^${REF_MARKER_SRC}$`);

/** Every ref carried by one marker: "[1]" → [1]; "[1, 2]" → [1, 2]. */
function refsInMarker(marker: string): number[] {
    if (!REF_MARKER_ONLY_RE.test(marker)) return [];
    const parts = marker.slice(1, -1).split(",").map((p) => p.trim());
    if (parts.length === 1) {
        // A lone [n] keeps its historical, permissive parse ([100], [007]).
        const n = Number(parts[0]);
        return Number.isInteger(n) && n > 0 ? [n] : [];
    }
    // A GROUP is stricter, because "[1,000]" is a formatted number in brackets,
    // not a citation of refs 1 and 0. Real refs are small unpadded indices into
    // agent_sources (top_k caps at 50), so every element must be 1..99 with no
    // leading zero; anything else means the bracket is prose, not a citation.
    const refs: number[] = [];
    for (const raw of parts) {
        if (!/^[1-9]\d?$/.test(raw)) return [];
        refs.push(Number(raw));
    }
    return refs;
}

/** Split any rendered text node on [n] markers → clickable citation chips. */
function withCitations(
    node: ReactNode,
    citations: AnswerCitation[],
    verifications: Record<number, CitationVerification> | undefined,
    trustScores: Record<number, number> | undefined,
    activeRef: number | null,
    onCitationClick: (ref: number) => void,
): ReactNode {
    if (typeof node === "string") {
        const parts = node.split(REF_MARKER_SPLIT_RE);
        if (parts.length === 1) return node;
        return parts.map((part, i) => {
            const refs = refsInMarker(part);
            if (!refs.length) return <Fragment key={i}>{part}</Fragment>;
            // A grouped marker becomes one chip per ref, so every source it
            // names is independently clickable and carries its own verdict.
            return (
                <Fragment key={i}>
                    {refs.map((ref) => (
                        <CitationRef
                            key={ref}
                            refNum={ref}
                            known={citations.some((c) => c.ref === ref)}
                            active={activeRef === ref}
                            verification={verifications?.[ref]}
                            trustScore={trustScores?.[ref]}
                            onCitationClick={onCitationClick}
                        />
                    ))}
                </Fragment>
            );
        });
    }
    if (Array.isArray(node)) {
        return node.map((n, i) => (
            <Fragment key={i}>
                {withCitations(n, citations, verifications, trustScores, activeRef, onCitationClick)}
            </Fragment>
        ));
    }
    return node;
}

export function Markdown({
    content,
    citations,
    verifications,
    trustScores,
    activeRef,
    onCitationClick,
}: MarkdownProps) {
    const cite = (children: ReactNode) =>
        withCitations(children, citations, verifications, trustScores, activeRef, onCitationClick);
    return (
        <div className="md-answer">
            <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                    p: ({ children }) => <p>{cite(children)}</p>,
                    li: ({ children }) => <li>{cite(children)}</li>,
                    h1: ({ children }) => <h3 className="font-display">{cite(children)}</h3>,
                    h2: ({ children }) => <h3 className="font-display">{cite(children)}</h3>,
                    h3: ({ children }) => <h4 className="font-display">{cite(children)}</h4>,
                    strong: ({ children }) => <strong>{cite(children)}</strong>,
                    em: ({ children }) => <em>{cite(children)}</em>,
                    th: ({ children }) => <th>{cite(children)}</th>,
                    td: ({ children }) => <td>{cite(children)}</td>,
                    a: ({ href, children }) => (
                        <a href={href} target="_blank" rel="noreferrer noopener">
                            {children}
                        </a>
                    ),
                    // GFM tables get a horizontal-scroll wrapper so wide tables never overflow the bubble.
                    table: ({ children }) => (
                        <div className="md-table-wrap">
                            <table>{children}</table>
                        </div>
                    ),
                    // A ```shinrai-viz fence → render the chart/kpi/timeline inline; any other code block is left alone.
                    pre: ({ children }) => {
                        const raw = vizRawFromPre(children);
                        return raw !== null ? (
                            <VizBlock raw={raw} onCitationClick={onCitationClick} />
                        ) : (
                            <pre>{children}</pre>
                        );
                    },
                }}
            >
                {content}
            </ReactMarkdown>
        </div>
    );
}

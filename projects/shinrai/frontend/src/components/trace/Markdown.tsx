"use client";

/**
 * Markdown — real rendered answers (founder UX directive 2026-06-11: no raw
 * markup on screen) with the [n] citation chips preserved as clickable refs.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * react-markdown (MIT) + remark-gfm; renders nothing dangerous (no raw HTML).
 */
import type { AnswerCitation } from "@core-events";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Fragment, type ReactNode } from "react";

interface MarkdownProps {
    content: string;
    citations: AnswerCitation[];
    activeRef: number | null;
    onCitationClick: (ref: number) => void;
}

/** Split any rendered text node on [n] markers → clickable citation chips. */
function withCitations(
    node: ReactNode,
    citations: AnswerCitation[],
    activeRef: number | null,
    onCitationClick: (ref: number) => void,
): ReactNode {
    if (typeof node === "string") {
        const parts = node.split(/(\[\d+\])/g);
        if (parts.length === 1) return node;
        return parts.map((part, i) => {
            const m = /^\[(\d+)\]$/.exec(part);
            if (!m) return <Fragment key={i}>{part}</Fragment>;
            const ref = Number(m[1]);
            const known = citations.some((c) => c.ref === ref);
            return (
                <button
                    key={i}
                    type="button"
                    className={`citation-ref ${activeRef === ref ? "underline" : ""}`}
                    onClick={() => known && onCitationClick(ref)}
                    disabled={!known}
                >
                    [{ref}]
                </button>
            );
        });
    }
    if (Array.isArray(node)) {
        return node.map((n, i) => (
            <Fragment key={i}>{withCitations(n, citations, activeRef, onCitationClick)}</Fragment>
        ));
    }
    return node;
}

export function Markdown({ content, citations, activeRef, onCitationClick }: MarkdownProps) {
    const cite = (children: ReactNode) =>
        withCitations(children, citations, activeRef, onCitationClick);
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
                    td: ({ children }) => <td>{cite(children)}</td>,
                    a: ({ href, children }) => (
                        <a href={href} target="_blank" rel="noreferrer noopener">
                            {children}
                        </a>
                    ),
                }}
            >
                {content}
            </ReactMarkdown>
        </div>
    );
}

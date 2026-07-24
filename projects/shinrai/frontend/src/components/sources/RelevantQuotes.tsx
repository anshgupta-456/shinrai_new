"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useApp } from "@/lib/app-context";

export type RelevantQuoteItem = {
    id: string;
    quote: string;
    eyebrow?: string | null;
    inlineDetail?: string | null;
    detail?: string | null;
};

interface RelevantQuotesProps {
    quotes: RelevantQuoteItem[];
    error?: string | null;
    isLoading?: boolean;
    activeQuoteId?: string | null;
    currentIndex?: number;
    citationRef?: number;
    onSelect?: (quote: RelevantQuoteItem, index: number) => void;
    onIndexChange?: (index: number) => void;
    /** Fly-in: quote body only — no title row or window controls. */
    excerptOnly?: boolean;
}

export function RelevantQuotes({
    quotes,
    error = null,
    isLoading = false,
    activeQuoteId = null,
    currentIndex = 0,
    citationRef,
    onSelect,
    onIndexChange,
    excerptOnly = false,
}: RelevantQuotesProps) {
    const { messages } = useApp();
    const [isExpanded, setIsExpanded] = useState(true);
    const [viewMode, setViewMode] = useState<"single" | "list">("single");
    const hasMultipleQuotes = quotes.length > 1;
    const currentQuote = quotes[currentIndex];

    useEffect(() => {
        if (!hasMultipleQuotes && viewMode === "list") setViewMode("single");
    }, [hasMultipleQuotes, viewMode]);

    return (
        <div className={`relevant-quotes ${excerptOnly ? "relevant-quotes--excerpt-only" : ""}`}>
            <div className="relevant-quotes-card">
                {!excerptOnly && (
                <div className="relevant-quotes-header">
                    <div className="relevant-quotes-title-row">
                        <p className="relevant-quotes-title">
                            {typeof citationRef === "number"
                                ? messages.citationN.replace("{n}", String(citationRef))
                                : messages.citation}
                        </p>
                        {hasMultipleQuotes && (
                            <div className="relevant-quotes-dots">
                                {quotes.map((quote, index) => (
                                    <button
                                        key={quote.id}
                                        type="button"
                                        onClick={() => onIndexChange?.(index)}
                                        className={`relevant-quotes-dot ${
                                            currentIndex === index ? "relevant-quotes-dot-active" : ""
                                        }`}
                                    >
                                        {index + 1}
                                    </button>
                                ))}
                            </div>
                        )}
                    </div>
                    <div className="relevant-quotes-toolbar">
                        <div className="relevant-quotes-view-toggle">
                            <div
                                className={`relevant-quotes-view-slider ${
                                    !isExpanded
                                        ? "relevant-quotes-view-slider-min"
                                        : hasMultipleQuotes && viewMode === "list"
                                          ? "relevant-quotes-view-slider-list"
                                          : "relevant-quotes-view-slider-single"
                                }`}
                            />
                            <button
                                type="button"
                                onClick={() => setIsExpanded(false)}
                                className={`relevant-quotes-view-btn ${!isExpanded ? "active" : ""}`}
                                title={messages.minimize}
                            >
                                −
                            </button>
                            <button
                                type="button"
                                onClick={() => {
                                    setIsExpanded(true);
                                    setViewMode("single");
                                }}
                                className={`relevant-quotes-view-btn ${
                                    isExpanded && viewMode === "single" ? "active" : ""
                                }`}
                                title={messages.singleQuote}
                            >
                                ▬
                            </button>
                            {hasMultipleQuotes && (
                                <button
                                    type="button"
                                    onClick={() => {
                                        setIsExpanded(true);
                                        setViewMode("list");
                                    }}
                                    className={`relevant-quotes-view-btn ${
                                        isExpanded && viewMode === "list" ? "active" : ""
                                    }`}
                                    title={messages.quoteList}
                                >
                                    ≡
                                </button>
                            )}
                        </div>
                    </div>
                </div>
                )}
                {(excerptOnly || isExpanded) && (
                    <div className={`relevant-quotes-body ${excerptOnly ? "relevant-quotes-body--excerpt-only" : ""}`}>
                        {isLoading ? (
                            <RelevantQuoteSkeleton />
                        ) : error ? (
                            <RelevantQuoteMessage tone="error">{error}</RelevantQuoteMessage>
                        ) : quotes.length > 0 ? (
                            viewMode === "list" ? (
                                <div className="relevant-quotes-list">
                                    {quotes.map((quote, index) => (
                                        <QuoteItem
                                            key={quote.id}
                                            quote={quote}
                                            isActive={activeQuoteId === quote.id}
                                            onClick={() => onSelect?.(quote, index)}
                                        />
                                    ))}
                                </div>
                            ) : currentQuote ? (
                                <QuoteItem
                                    quote={currentQuote}
                                    isActive={activeQuoteId === currentQuote.id}
                                    onClick={() => onSelect?.(currentQuote, currentIndex)}
                                />
                            ) : null
                        ) : (
                            <RelevantQuoteMessage>{messages.noRelevantQuotes}</RelevantQuoteMessage>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}

function RelevantQuoteSkeleton() {
    return (
        <div className="relevant-quote-skeleton">
            <div className="relevant-quote-skeleton-line relevant-quote-skeleton-line-short" />
            <div className="relevant-quote-skeleton-line" />
            <div className="relevant-quote-skeleton-line" />
            <div className="relevant-quote-skeleton-line relevant-quote-skeleton-line-mid" />
        </div>
    );
}

function RelevantQuoteMessage({
    children,
    tone = "neutral",
}: {
    children: ReactNode;
    tone?: "neutral" | "error";
}) {
    return (
        <div className={`relevant-quote-message ${tone === "error" ? "relevant-quote-message-error" : ""}`}>
            <p>{children}</p>
        </div>
    );
}

function QuoteItem({
    quote,
    isActive,
    onClick,
}: {
    quote: RelevantQuoteItem;
    isActive: boolean;
    onClick: () => void;
}) {
    return (
        <button type="button" onClick={onClick} className={`relevant-quote-item ${isActive ? "active" : ""}`}>
            <div className="relevant-quote-item-inner">
                {quote.eyebrow && <p className="relevant-quote-eyebrow">{quote.eyebrow}</p>}
                <p className="relevant-quote-text">
                    &ldquo;{quote.quote.replace(/"/g, "'")}&rdquo;
                    {quote.inlineDetail && (
                        <span className="relevant-quote-inline-detail"> ({quote.inlineDetail})</span>
                    )}
                </p>
                {quote.detail && <p className="relevant-quote-detail">{quote.detail}</p>}
            </div>
        </button>
    );
}

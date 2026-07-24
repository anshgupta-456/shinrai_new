"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { productPath } from "@/lib/product-routes";

interface FactorySketchToolbarProps {
    linkedCaseId: string | null;
    sourcePageCount: number;
    sourceName: string | null;
    uploadLabel: string;
    sampleLabel: string;
    sampleSelectLabel: string;
    sampleOptions: Array<{ id: string; label: string }>;
    selectedSampleId: string;
    onSampleChange: (sampleId: string) => void;
    corpusLabel: string;
    corpusSelectLabel: string;
    corpusOptions: Array<{ slug: string; label: string; tier: string }>;
    selectedCorpusSlug: string;
    onCorpusChange: (slug: string) => void;
    onRunCorpus: () => void;
    editLabel: string;
    uploadDisabled: boolean;
    sampleDisabled: boolean;
    showEdit: boolean;
    editDisabled: boolean;
    onUpload: (file: File | null) => void;
    onRunSample: () => void;
    onToggleEdit: () => void;
    statusText: string | null;
    statusClass: string;
    error: string | null;
    previewNote: string | null;
    clarifyNotes: Array<{ code: string; message: string }>;
    evalSlot?: ReactNode;
}

export function FactorySketchToolbar({
    linkedCaseId,
    sourcePageCount,
    sourceName,
    uploadLabel,
    sampleLabel,
    sampleSelectLabel,
    sampleOptions,
    selectedSampleId,
    onSampleChange,
    corpusLabel,
    corpusSelectLabel,
    corpusOptions,
    selectedCorpusSlug,
    onCorpusChange,
    onRunCorpus,
    editLabel,
    uploadDisabled,
    sampleDisabled,
    showEdit,
    editDisabled,
    onUpload,
    onRunSample,
    onToggleEdit,
    statusText,
    statusClass,
    error,
    previewNote,
    clarifyNotes,
    evalSlot,
}: FactorySketchToolbarProps) {
    const hasAlert = Boolean(error || previewNote || clarifyNotes.length > 0);
    const hasTrail = Boolean(statusText || linkedCaseId || sourcePageCount > 0 || sourceName || evalSlot);

    return (
        <header className="factory-sketch-bar shrink-0">
            <div className="factory-sketch-bar-row">
                <div className="factory-sketch-bar-actions">
                    <label className="shinrai-btn shinrai-btn-primary cursor-pointer">
                        {uploadLabel}
                        <input
                            type="file"
                            accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
                            hidden
                            disabled={uploadDisabled}
                            onChange={(e) => {
                                onUpload(e.target.files?.[0] ?? null);
                                e.target.value = "";
                            }}
                        />
                    </label>
                    {sampleOptions.length > 0 && (
                        <label className="factory-sketch-bar-sample-select">
                            <span className="sr-only">{sampleSelectLabel}</span>
                            <select
                                className="shinrai-input factory-sketch-bar-select"
                                value={selectedSampleId}
                                disabled={sampleDisabled}
                                onChange={(e) => onSampleChange(e.target.value)}
                            >
                                {sampleOptions.map((opt) => (
                                    <option key={opt.id} value={opt.id}>
                                        {opt.label}
                                    </option>
                                ))}
                            </select>
                        </label>
                    )}
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost"
                        disabled={sampleDisabled}
                        onClick={onRunSample}
                    >
                        {sampleLabel}
                    </button>
                    {corpusOptions.length > 0 && (
                        <>
                            <label className="factory-sketch-bar-sample-select">
                                <span className="sr-only">{corpusSelectLabel}</span>
                                <select
                                    className="shinrai-input factory-sketch-bar-select"
                                    value={selectedCorpusSlug}
                                    disabled={uploadDisabled}
                                    onChange={(e) => onCorpusChange(e.target.value)}
                                    title={corpusSelectLabel}
                                >
                                    {["easy", "standard", "complex", "guide", "unknown"].map((tier) => {
                                        const group = corpusOptions.filter((o) => o.tier === tier);
                                        if (!group.length) return null;
                                        return (
                                            <optgroup key={tier} label={`${tier} (${group.length})`}>
                                                {group.map((opt) => (
                                                    <option key={opt.slug} value={opt.slug}>
                                                        {opt.label}
                                                    </option>
                                                ))}
                                            </optgroup>
                                        );
                                    })}
                                </select>
                            </label>
                            <button
                                type="button"
                                className="shinrai-btn shinrai-btn-ghost"
                                disabled={uploadDisabled || !selectedCorpusSlug}
                                onClick={onRunCorpus}
                            >
                                {corpusLabel}
                            </button>
                        </>
                    )}
                    {showEdit && (
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost"
                            disabled={editDisabled}
                            onClick={onToggleEdit}
                        >
                            {editLabel}
                        </button>
                    )}
                </div>

                {hasTrail && (
                    <div className="factory-sketch-bar-trail">
                        {statusText && (
                            <div className="factory-sketch-bar-status" aria-live="polite">
                                <span className={`factory-status-pill ${statusClass}`.trim()}>
                                    <span className="factory-status-dot" aria-hidden />
                                    {statusText}
                                </span>
                            </div>
                        )}
                        {(linkedCaseId || sourcePageCount > 0 || sourceName || evalSlot) && (
                            <div className="factory-sketch-bar-meta">
                                {sourceName && (
                                    <span className="factory-sketch-bar-meta-name" title={sourceName}>
                                        {sourceName}
                                    </span>
                                )}
                                {sourcePageCount > 0 && (
                                    <span className="factory-sketch-bar-meta-stat">{sourcePageCount} pg</span>
                                )}
                                {linkedCaseId && (
                                    <Link
                                        href={productPath("factory", `cases/${linkedCaseId}`)}
                                        className="factory-sketch-bar-case"
                                    >
                                        {linkedCaseId}
                                    </Link>
                                )}
                                {evalSlot}
                            </div>
                        )}
                    </div>
                )}
            </div>

            {hasAlert && (
                <div className="factory-sketch-bar-alerts" role="status">
                    {error && <p className="factory-sketch-bar-alert factory-sketch-bar-alert-danger">{error}</p>}
                    {previewNote && !error && (
                        <p className="factory-sketch-bar-alert factory-sketch-bar-alert-note">{previewNote}</p>
                    )}
                    {clarifyNotes.length > 0 && (
                        <ul className="factory-sketch-bar-alert factory-sketch-bar-alert-clarify">
                            {clarifyNotes.map((c) => (
                                <li key={c.code}>{c.message}</li>
                            ))}
                        </ul>
                    )}
                </div>
            )}
        </header>
    );
}

"use client";

import { useMemo } from "react";

type SpecText = { ja?: string; en?: string; text?: string };

type Props = {
    spec: SpecText | null | undefined;
    locale: "ja" | "en";
    title: string;
    hint: string;
};

/** Read-only extracted spec from the pipeline — edits belong in the clarify panel or copilot. */
export function FactorySpecPanel({ spec, locale, title, hint }: Props) {
    const text = useMemo(() => {
        if (!spec) return "";
        if (locale === "ja") return spec.ja ?? spec.text ?? "";
        return spec.en ?? spec.text ?? "";
    }, [spec, locale]);

    if (!text) return null;

    return (
        <section className="factory-spec-panel">
            <header className="factory-spec-header">
                <h4 className="factory-spec-title">{title}</h4>
                <p className="factory-spec-hint text-xs text-[var(--color-muted)]">{hint}</p>
            </header>
            <pre className="factory-spec-text">{text}</pre>
        </section>
    );
}

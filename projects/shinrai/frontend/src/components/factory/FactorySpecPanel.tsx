"use client";

import { useMemo, useState } from "react";

type SpecText = { ja?: string; en?: string; text?: string };

type Props = {
    spec: SpecText | null | undefined;
    locale: "ja" | "en";
    title: string;
    hint: string;
};

export function FactorySpecPanel({ spec, locale, title, hint }: Props) {
    const initial = useMemo(() => {
        if (!spec) return "";
        if (locale === "ja") return spec.ja ?? spec.text ?? "";
        return spec.en ?? spec.text ?? "";
    }, [spec, locale]);

    const [draft, setDraft] = useState(initial);

    if (!spec && !draft) return null;

    return (
        <section className="factory-spec-panel">
            <header className="factory-spec-header">
                <h4 className="factory-spec-title">{title}</h4>
                <p className="factory-spec-hint text-xs text-[var(--color-muted)]">{hint}</p>
            </header>
            <textarea
                className="factory-spec-textarea"
                rows={8}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                spellCheck={false}
            />
        </section>
    );
}

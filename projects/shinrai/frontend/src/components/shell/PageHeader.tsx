/**
 * PageHeader — the shared page hero, ported from the Homepage Presets
 * `app-shell.tsx` (`PageHeader`). Clean light card — no photo wash.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { ReactNode } from "react";

export function PageHeader({
    eyebrow,
    title,
    subtitle,
    accent,
    right,
}: {
    eyebrow?: string;
    title: string;
    subtitle?: string;
    accent?: ReactNode;
    right?: ReactNode;
}) {
    return (
        <section className="relative mb-5 overflow-hidden rounded-3xl border border-slate-200/70 bg-white p-6 shadow-sm">
            <div className="flex items-start justify-between gap-6">
                <div className="min-w-0">
                    {eyebrow && (
                        <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-600">
                            {eyebrow}
                        </div>
                    )}
                    <h1 className="font-serif text-3xl leading-tight text-slate-900">{title}</h1>
                    {subtitle && <p className="mt-1.5 max-w-xl text-sm text-slate-600">{subtitle}</p>}
                    {accent}
                </div>
                {right}
            </div>
        </section>
    );
}

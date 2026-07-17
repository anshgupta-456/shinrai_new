/**
 * PageHeader — the shared page hero, ported 1:1 from the Homepage Presets
 * `app-shell.tsx` (`PageHeader`). Same classes, serif title, bg-japan wash and
 * shadow. Used by every route page so they all match the preset design.
 * In Next the bg-japan asset is served from /public (not an import).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { ReactNode } from "react";

const BG = "/bg-japan.jpg";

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
        <section className="relative mb-5 overflow-hidden rounded-3xl border border-slate-200/70 bg-white/80 p-6 shadow-[0_20px_60px_-30px_rgba(30,41,90,0.35)] backdrop-blur">
            <div
                className="pointer-events-none absolute inset-0 bg-no-repeat opacity-60"
                style={{ backgroundImage: `url(${BG})`, backgroundSize: "100% 100%" }}
            />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-white via-white/60 to-white/10" />
            <div className="relative flex items-start justify-between gap-6">
                <div className="min-w-0">
                    {eyebrow && (
                        <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">
                            {eyebrow}
                        </div>
                    )}
                    <h1 className="font-serif text-3xl leading-tight text-slate-900">{title}</h1>
                    {subtitle && <p className="mt-1.5 max-w-xl text-sm text-slate-500">{subtitle}</p>}
                    {accent}
                </div>
                {right}
            </div>
        </section>
    );
}

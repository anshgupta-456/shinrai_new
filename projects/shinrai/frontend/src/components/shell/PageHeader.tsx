/**
 * PageHeader — shared page hero with the bg-japan wash (Homepage Presets parity).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import type { ReactNode } from "react";
import { HeroJapanBackdrop } from "@/components/shell/ShellPageBackdrop";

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
            <HeroJapanBackdrop />
            <div className="relative flex items-start justify-between gap-6">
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

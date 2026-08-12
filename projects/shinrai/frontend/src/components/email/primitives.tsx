"use client";

/**
 * primitives.tsx — the Email workspace's shared visual atoms (A6).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Ported from the founder's `email.tsx`. Kept in one place so the conversation
 * pane, the insights pane and the context cards cannot drift into three slightly
 * different card chromes.
 */
import type { ReactNode } from "react";

export type Loc = "en" | "ja";
export const tr = (loc: Loc, en: string, ja: string) => (loc === "ja" ? ja : en);

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
    return (
        <div
            className={`overflow-hidden rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur ${className}`}
        >
            {children}
        </div>
    );
}

export function CardHead({
    icon,
    title,
    note,
}: {
    icon?: ReactNode;
    title: string;
    note?: string;
}) {
    return (
        <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
            <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                {icon} {title}
            </span>
            {note && <span className="ml-auto truncate text-[11px] text-slate-400">{note}</span>}
        </div>
    );
}

export function Metric({
    icon,
    value,
    label,
    onClick,
}: {
    icon: ReactNode;
    value: string;
    label: string;
    onClick?: () => void;
}) {
    const inner = (
        <>
            <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
                {icon}
                {value}
            </div>
            <div className="mt-0.5 text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
        </>
    );
    if (!onClick) return <div className="bg-white px-3 py-3">{inner}</div>;
    return (
        <button type="button" onClick={onClick} className="bg-white px-3 py-3 text-left hover:bg-slate-50">
            {inner}
        </button>
    );
}

export function Fact({ label, value, tone }: { label: string; value: string; tone?: string }) {
    return (
        <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
            <div className={`text-xs ${tone ?? "text-slate-700"}`}>{value}</div>
        </div>
    );
}

/**
 * A row in a context card. `href` renders the title as a real link when the
 * source gave us one; without a URL it stays inert rather than faking an action.
 */
export function ContextRow({
    icon,
    title,
    meta,
    href,
}: {
    icon: ReactNode;
    title: string;
    meta: string;
    href?: string;
}) {
    return (
        <div className="rounded-xl border border-slate-200 p-2.5">
            <div className="flex items-start gap-2">
                <span className="mt-0.5 shrink-0">{icon}</span>
                <div className="min-w-0 flex-1">
                    {href ? (
                        <a
                            href={href}
                            target="_blank"
                            rel="noreferrer"
                            className="block truncate text-xs font-medium text-indigo-700 hover:underline"
                        >
                            {title}
                        </a>
                    ) : (
                        <div className="truncate text-xs font-medium text-slate-800">{title}</div>
                    )}
                    <div className="truncate text-[11px] text-slate-400">{meta}</div>
                </div>
            </div>
        </div>
    );
}

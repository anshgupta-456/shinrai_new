"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { HankoSeal } from "@/components/brand/HankoSeal";

const CORP_NAV = [
    { href: "/assistant", key: "assistant" as const },
    { href: "/email", key: "email" as const },
    { href: "/calendar", key: "calendar" as const },
    { href: "/meetings", key: "meetings" as const },
    { href: "/files", key: "files" as const },
    { href: "/brain", key: "brain" as const },
    { href: "/approvals", key: "approvals" as const },
    { href: "/settings", key: "settings" as const },
];

const EDU_NAV = [
    { href: "/assistant", key: "assistant" as const },
    { href: "/education/grading", key: "grading" as const },
    { href: "/education/exams", key: "exams" as const },
    { href: "/files", key: "files" as const },
    { href: "/approvals", key: "approvals" as const },
    { href: "/settings", key: "settings" as const },
];

export function Sidebar() {
    const pathname = usePathname();
    const { messages, product } = useApp();
    const nav = product === "education" ? EDU_NAV : CORP_NAV;

    return (
        <aside className="flex w-56 shrink-0 flex-col border-r border-[var(--line)] bg-[var(--surface)]">
            <div className="border-b border-[var(--line)] px-4 py-5">
                <div className="flex items-center gap-2">
                    <HankoSeal size={24} />
                    <div className="font-display text-xl font-semibold tracking-tight">
                        {messages.brand}
                    </div>
                </div>
                <p className="mt-1 text-xs text-[var(--color-muted)]">{messages.tagline}</p>
            </div>
            <nav className="flex flex-1 flex-col gap-1 p-3">
                {nav.map((item) => {
                    const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                    return (
                        <Link
                            key={item.href}
                            href={item.href}
                            className={`rounded-lg px-3 py-2 text-sm transition ${
                                active
                                    ? "bg-[color-mix(in_srgb,var(--accent)_14%,transparent)] font-medium text-[var(--accent)]"
                                    : "text-[var(--fg)] hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)]"
                            }`}
                        >
                            {messages[item.key]}
                        </Link>
                    );
                })}
            </nav>
        </aside>
    );
}

export function TopBar() {
    const { session, messages, product, setProduct, locale, setLocale, setSession } = useApp();

    return (
        <header className="flex items-center justify-between border-b border-[var(--line)] bg-[var(--surface)] px-6 py-3">
            <div className="text-sm text-[var(--color-muted)]">
                {session?.tenantId}
                {" · "}
                {product === "corporate" ? messages.corporate : messages.education}
            </div>
            <div className="flex items-center gap-2">
                <select
                    className="rounded border border-[var(--line)] bg-transparent px-2 py-1 text-sm"
                    value={product}
                    onChange={(e) => setProduct(e.target.value as typeof product)}
                >
                    <option value="corporate">{messages.corporate}</option>
                    <option value="education">{messages.education}</option>
                </select>
                <select
                    className="rounded border border-[var(--line)] bg-transparent px-2 py-1 text-sm"
                    value={locale}
                    onChange={(e) => setLocale(e.target.value as typeof locale)}
                >
                    <option value="en">EN</option>
                    <option value="ja">JA</option>
                </select>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost"
                    onClick={() => setSession(null)}
                >
                    {messages.signOut}
                </button>
            </div>
        </header>
    );
}

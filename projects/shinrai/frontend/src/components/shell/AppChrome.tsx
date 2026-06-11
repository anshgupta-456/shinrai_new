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
    { href: "/brain", key: "brain" as const },
    { href: "/approvals", key: "approvals" as const },
    { href: "/settings", key: "settings" as const },
];

export function Sidebar({ open = false, onClose }: { open?: boolean; onClose?: () => void }) {
    const pathname = usePathname();
    const { messages, product } = useApp();
    const nav = product === "education" ? EDU_NAV : CORP_NAV;

    return (
        <>
            {open && (
                <button
                    type="button"
                    aria-label={messages.close}
                    className="fixed inset-0 z-30 bg-black/40 md:hidden"
                    onClick={onClose}
                />
            )}
            <aside
                className={`fixed inset-y-0 left-0 z-40 flex w-56 shrink-0 flex-col border-r border-[var(--line)] bg-[var(--surface)] transition-transform duration-200 md:static md:translate-x-0 ${
                    open ? "translate-x-0 shadow-[var(--shadow-3)]" : "-translate-x-full md:shadow-none"
                }`}
            >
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
                            onClick={onClose}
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
        </>
    );
}

export function TopBar({ onMenu }: { onMenu?: () => void }) {
    const { session, messages, product, setProduct, locale, setLocale, setSession } = useApp();

    return (
        <header className="flex items-center justify-between gap-2 border-b border-[var(--line)] bg-[var(--surface)] px-4 py-3 md:px-6">
            <div className="flex min-w-0 items-center gap-2">
                <button
                    type="button"
                    aria-label={messages.menu}
                    className="shinrai-btn shinrai-btn-ghost px-2 md:hidden"
                    onClick={onMenu}
                >
                    ☰
                </button>
                <div className="hidden truncate text-sm text-[var(--color-muted)] sm:block">
                    {session?.tenantId}
                    {" · "}
                    {product === "corporate" ? messages.corporate : messages.education}
                </div>
            </div>
            <div className="flex items-center gap-2">
                <select
                    name="product"
                    aria-label={messages.product}
                    className="rounded border border-[var(--line)] bg-transparent px-2 py-1 text-sm"
                    value={product}
                    onChange={(e) => setProduct(e.target.value as typeof product)}
                >
                    <option value="corporate">{messages.corporate}</option>
                    <option value="education">{messages.education}</option>
                </select>
                <select
                    name="locale"
                    aria-label="Language"
                    className="rounded border border-[var(--line)] bg-transparent px-2 py-1 text-sm"
                    value={locale}
                    onChange={(e) => setLocale(e.target.value as typeof locale)}
                >
                    <option value="en">EN</option>
                    <option value="ja">JA</option>
                </select>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost whitespace-nowrap"
                    onClick={() => setSession(null)}
                >
                    {messages.signOut}
                </button>
            </div>
        </header>
    );
}

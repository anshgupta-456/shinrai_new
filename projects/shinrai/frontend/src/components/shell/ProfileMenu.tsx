"use client";

/**
 * ProfileMenu — the account dropdown: identity block + grouped controls
 * (appearance · language · product · settings · sign out).
 *
 * `variant="sidebar"` (the only placement as of 2026-07-13 — founder removed the
 * top-bar avatar so there is ONE profile affordance) renders the sidebar-footer
 * trigger and opens the popover upward. `variant="topbar"` keeps the legacy
 * round-avatar trigger.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { switchProduct } from "@/lib/coreClient";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function ProfileMenu({ variant = "topbar" }: { variant?: "topbar" | "sidebar" }) {
    const { session, messages, product, setProduct, locale, setLocale, setSession, skuPin } =
        useApp();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const ref = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!open) return;
        const onDown = (e: MouseEvent) => {
            if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
        };
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") setOpen(false);
        };
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => {
            document.removeEventListener("mousedown", onDown);
            document.removeEventListener("keydown", onKey);
        };
    }, [open]);

    if (!session) return null;
    const initial = (session.tenantId.replace(/^tenant-/, "")[0] ?? "S").toUpperCase();

    const Row = ({
        children,
        onClick,
        href,
    }: {
        children: React.ReactNode;
        onClick?: () => void;
        href?: string;
    }) => {
        const cls =
            "flex w-full items-center gap-3 px-4 py-2 text-left text-sm text-slate-800 hover:bg-slate-100 hover:text-slate-900";
        return href ? (
            <Link href={href} className={cls} onClick={() => setOpen(false)}>
                {children}
            </Link>
        ) : (
            <button type="button" className={cls} onClick={onClick}>
                {children}
            </button>
        );
    };

    const productLabel =
        product === "corporate"
            ? messages.corporate
            : product === "education"
              ? messages.education
              : messages.factory;

    return (
        <div className="relative" ref={ref}>
            {variant === "sidebar" ? (
                <button
                    type="button"
                    aria-label={messages.account}
                    aria-expanded={open}
                    // In the collapsed icon rail only the avatar survives; the
                    // identity text and chevron would overflow a 3rem column.
                    // `title` keeps the identity reachable on hover.
                    title={`${session.tenantId} · ${productLabel}`}
                    className="flex w-full items-center gap-2 rounded-xl border border-white/10 bg-white/5 p-2 text-left transition hover:bg-white/10 group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:border-transparent group-data-[collapsible=icon]:bg-transparent group-data-[collapsible=icon]:p-0"
                    onClick={() => setOpen((o) => !o)}
                >
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white text-xs font-semibold text-indigo-900">
                        {initial}
                    </span>
                    <span className="min-w-0 flex-1 group-data-[collapsible=icon]:hidden">
                        <span className="block truncate text-sm font-medium text-white">
                            {session.tenantId}
                        </span>
                        <span className="flex items-center gap-1 text-[11px] text-slate-400">
                            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                            <span className="truncate">{productLabel}</span>
                        </span>
                    </span>
                    <ChevronDown
                        className={`h-4 w-4 shrink-0 text-slate-400 transition group-data-[collapsible=icon]:hidden ${open ? "rotate-180" : ""}`}
                    />
                </button>
            ) : (
                <button
                    type="button"
                    aria-label={messages.account}
                    aria-expanded={open}
                    className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-sm font-semibold text-white shadow-[var(--shadow-1)] transition hover:shadow-[var(--shadow-2)]"
                    onClick={() => setOpen((o) => !o)}
                >
                    {initial}
                </button>
            )}
            {open && (
                <div
                    className={`shinrai-popover absolute z-50 overflow-hidden py-1 ${
                        variant === "sidebar"
                            ? "bottom-full left-0 mb-2 w-full min-w-[16rem]"
                            : "top-10 right-0 w-72"
                    }`}
                >
                    <div className="flex items-center gap-3 px-4 py-3">
                        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-base font-semibold text-white">
                            {initial}
                        </span>
                        <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-slate-900">{session.tenantId}</p>
                            <p className="truncate text-xs text-slate-600">
                                {product === "corporate"
                                    ? messages.corporate
                                    : product === "education"
                                      ? messages.education
                                      : messages.factory}
                            </p>
                        </div>
                    </div>
                    <hr className="border-[var(--line)]" />
                    <div className="profile-language-control px-4 py-2">
                        <div className="mb-2 flex items-center gap-3 text-sm font-medium text-slate-800">
                            <span aria-hidden>文A</span>
                            <span>{messages.displayLanguage}</span>
                        </div>
                        <div className="profile-language-options" role="group" aria-label={messages.displayLanguage}>
                            {(["en", "ja"] as const).map((option) => (
                                <button
                                    key={option}
                                    type="button"
                                    className={`profile-language-option ${
                                        locale === option ? "profile-language-option-active" : ""
                                    }`}
                                    aria-pressed={locale === option}
                                    onClick={() => setLocale(option)}
                                >
                                    {languageName(locale, option)}
                                </button>
                            ))}
                        </div>
                    </div>
                    {skuPin === null ? (
                    <Row
                        onClick={() => {
                            void (async () => {
                                const next =
                                    product === "corporate"
                                        ? "education"
                                        : product === "education"
                                          ? "factory"
                                          : "corporate";
                                try {
                                    const switched = await switchProduct(session.token, next);
                                    setSession({
                                        ...session,
                                        token: switched.token,
                                        tenantId: switched.tenantId,
                                        product: switched.product,
                                    });
                                    setProduct(switched.product);
                                    router.push(productPath(switched.product, "assistant"));
                                } catch {
                                    setProduct(next);
                                    router.push(productPath(next, "assistant"));
                                }
                                setOpen(false);
                            })();
                        }}
                    >
                        <span aria-hidden>⇄</span>
                        {messages.switchProduct}:{" "}
                        {product === "corporate"
                            ? messages.education
                            : product === "education"
                              ? messages.factory
                              : messages.corporate}
                    </Row>
                    ) : null}
                    <hr className="border-[var(--line)]" />
                    <Row href={productPath(product, "settings")}>
                        <span aria-hidden>⚙</span>
                        {messages.settings}
                    </Row>
                    <Row
                        onClick={() => {
                            setSession(null);
                            setOpen(false);
                            router.replace("/login");
                        }}
                    >
                        <span aria-hidden>↪</span>
                        {messages.signOut}
                    </Row>
                </div>
            )}
        </div>
    );
}

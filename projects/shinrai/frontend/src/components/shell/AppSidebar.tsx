"use client";

/**
 * AppSidebar — the SHINRAI navigation sidebar, built on the ported shadcn/Radix
 * `Sidebar` primitives (components/shadcn/sidebar). Same structure/spacing as the
 * Homepage Presets `app-sidebar`, wired to real product-scoped routing, i18n and
 * session. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { NavIcon } from "@/components/ui/NavIcons";
import { ProfileMenu } from "@/components/shell/ProfileMenu";
import { ShinraiHankoLogo } from "@/components/brand/ShinraiHankoLogo";
import { EmailRail } from "@/components/email/EmailRail";
import { useEmailRailData } from "@/lib/email-view";
import type { GmailLabel } from "@/lib/coreClient";
import {
    Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent,
    SidebarGroupLabel, SidebarHeader, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
} from "@/components/shadcn/sidebar";

const CORP_NAV = [
    { segment: "home", key: "home" as const },
    { segment: "assistant", key: "assistant" as const },
    { segment: "email", key: "email" as const },
    { segment: "calendar", key: "calendar" as const },
    { segment: "meetings", key: "meetings" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];
const EDU_NAV = [
    { segment: "home", key: "home" as const },
    { segment: "assistant", key: "assistant" as const },
    { segment: "grading", key: "grading" as const },
    { segment: "exams", key: "exams" as const },
    { segment: "gradebook", key: "gradebook" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];
const FACTORY_NAV = [
    { segment: "home", key: "home" as const },
    { segment: "assistant", key: "assistant" as const },
    { segment: "email", key: "email" as const },
    { segment: "cases", key: "rfqCockpit" as const },
    { segment: "sketch", key: "sketch" as const },
    { segment: "quotes", key: "quotes" as const },
    { segment: "files", key: "files" as const },
    { segment: "brain", key: "brain" as const },
    { segment: "approvals", key: "approvals" as const },
];

export function AppSidebar() {
    const pathname = usePathname();
    const { messages, product, locale } = useApp();
    const nav = product === "education" ? EDU_NAV : product === "factory" ? FACTORY_NAV : CORP_NAV;
    const emailHref = productPath(product, "email");
    const onEmail = pathname === emailHref || pathname.startsWith(`${emailHref}/`);
    const rail = useEmailRailData();

    const sectionLabel =
        product === "education"
            ? messages.education?.toUpperCase() ?? "EDUCATION"
            : product === "factory"
              ? messages.factory?.toUpperCase() ?? "FACTORY"
              : messages.corporate?.toUpperCase() ?? "CORPORATE";

    return (
        // `collapsible="icon"` (not the default "offcanvas"): collapsing must NARROW
        // the rail, never remove it. Navigation that disappears entirely forces a
        // round trip through the toggle to reach any other page, which is worse
        // than the space it saves. Every item keeps a tooltip so the icon rail is
        // still fully usable.
        <Sidebar
            collapsible="icon"
            // `--color-navy` not a literal: the rail was pinned to #0f1633 in two places,
            // which is the "no new colours outside the tokens" rule (§6) broken in the one
            // component where it shows most. :root still resolves it to that exact value,
            // so Corporate and Factory are byte-identical; Education re-points it to ink.
            className="border-r-0 bg-[var(--color-navy)] text-[var(--color-navy-text)] [&_[data-sidebar=sidebar]]:bg-[var(--color-navy)]"
        >
            <SidebarHeader className="px-4 py-5 group-data-[collapsible=icon]:px-2">
                <Link
                    href={productPath(product, "home")}
                    className="flex items-center gap-2.5 group-data-[collapsible=icon]:justify-center"
                    title="SHINRAI"
                >
                    <ShinraiHankoLogo size={36} />
                    <div className="flex min-w-0 flex-col leading-tight group-data-[collapsible=icon]:hidden">
                        <span className="truncate text-sm font-semibold tracking-[0.22em] text-white">SHINRAI</span>
                        <span className="text-[10px] tracking-[0.15em] text-slate-500">信 · trust</span>
                    </div>
                </Link>
            </SidebarHeader>

            <SidebarContent className="px-2">
                {/* A6 — on the Email route the rail becomes a WORK QUEUE. The
                    sidebar stops asking "which folder?" and starts answering
                    "what needs me?"; "Back to workspace" keeps product nav one
                    click away. Counts are published by the page (see
                    lib/email-view) so the sidebar issues no fetch of its own. */}
                {onEmail ? (
                    <EmailRail
                        locale={locale === "ja" ? "ja" : "en"}
                        homeHref={productPath(product, "home")}
                        counts={rail.counts}
                        unreadCount={rail.unread}
                        totalCount={rail.total}
                        labels={rail.labels as GmailLabel[]}
                    />
                ) : (
                <SidebarGroup>
                    <SidebarGroupLabel className="text-[10px] font-semibold tracking-[0.18em] text-slate-500">
                        {sectionLabel}
                    </SidebarGroupLabel>
                    <SidebarGroupContent>
                        <SidebarMenu>
                            {nav.map((item) => {
                                const href = productPath(product, item.segment);
                                const active = pathname === href || pathname.startsWith(`${href}/`);
                                return (
                                    <SidebarMenuItem key={item.segment}>
                                        <SidebarMenuButton
                                            asChild
                                            isActive={active}
                                            // The tooltip is what keeps the collapsed rail
                                            // usable — it only renders when collapsed.
                                            tooltip={messages[item.key]}
                                            // Tokens, not literals: `bg-indigo-600` and the rgba shadow pinned the active
                                            // pill to indigo regardless of SKU, so the one element telling you
                                            // where you are was the one element that ignored the theme. :root
                                            // keeps the indigo for Corporate and Factory.
                                            className="h-10 rounded-lg text-[var(--color-navy-text)] hover:bg-[var(--color-navy-hover)] hover:text-[var(--color-navy-text-active)] data-[active=true]:bg-[var(--color-navy-active)] data-[active=true]:font-semibold data-[active=true]:text-[var(--color-navy-text-active)] data-[active=true]:shadow-[0_6px_20px_-6px_color-mix(in_srgb,var(--color-navy-active)_60%,transparent)]"
                                        >
                                            <Link href={href}>
                                                <NavIcon name={item.key} className="h-4 w-4 shrink-0" />
                                                <span className="text-sm">{messages[item.key]}</span>
                                            </Link>
                                        </SidebarMenuButton>
                                    </SidebarMenuItem>
                                );
                            })}
                        </SidebarMenu>
                    </SidebarGroupContent>
                </SidebarGroup>
                )}
            </SidebarContent>

            <SidebarFooter className="p-3 group-data-[collapsible=icon]:p-2">
                {/* The ONE profile affordance (the top-bar avatar was removed 2026-07-13):
                    identity + appearance · language · product · settings · sign out. */}
                <ProfileMenu variant="sidebar" />
            </SidebarFooter>
        </Sidebar>
    );
}

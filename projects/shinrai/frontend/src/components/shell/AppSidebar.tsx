"use client";

/**
 * AppSidebar — the SHINRAI navigation sidebar, built on the ported shadcn/Radix
 * `Sidebar` primitives (components/shadcn/sidebar). Same structure/spacing as the
 * Homepage Presets `app-sidebar`, wired to real product-scoped routing, i18n and
 * session. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Settings } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { NavIcon } from "@/components/ui/NavIcons";
import { ProfileMenu } from "@/components/shell/ProfileMenu";
import {
    Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent,
    SidebarGroupLabel, SidebarHeader, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
    SidebarRail,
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
    const { messages, product } = useApp();
    const nav = product === "education" ? EDU_NAV : product === "factory" ? FACTORY_NAV : CORP_NAV;

    const sectionLabel =
        product === "education"
            ? messages.education?.toUpperCase() ?? "EDUCATION"
            : product === "factory"
              ? messages.factory?.toUpperCase() ?? "FACTORY"
              : messages.corporate?.toUpperCase() ?? "CORPORATE";

    return (
        <Sidebar
            collapsible="icon"
            className="border-r-0 bg-[#0f1633] text-slate-200 [&_[data-sidebar=sidebar]]:bg-[#0f1633]"
        >
            <SidebarHeader className="px-4 py-5 group-data-[collapsible=icon]:px-0 group-data-[collapsible=icon]:py-4">
                <Link
                    href={productPath(product, "home")}
                    className="flex items-center gap-2.5 group-data-[collapsible=icon]:justify-center"
                >
                    <span className="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded-lg bg-black/40 ring-1 ring-orange-500/20">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src="/shinrai-logo.png" alt="SHINRAI" className="h-9 w-9 object-cover" />
                    </span>
                    <div className="flex min-w-0 flex-col leading-tight group-data-[collapsible=icon]:hidden">
                        <span className="truncate text-sm font-semibold tracking-[0.22em] text-white">SHINRAI</span>
                        <span className="text-[10px] tracking-[0.15em] text-slate-500">信 · trust</span>
                    </div>
                </Link>
            </SidebarHeader>

            <SidebarContent className="px-2">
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
                                            tooltip={messages[item.key]}
                                            className="h-10 rounded-lg text-slate-300 hover:bg-white/5 hover:text-white data-[active=true]:bg-indigo-600 data-[active=true]:font-semibold data-[active=true]:text-white data-[active=true]:shadow-[0_6px_20px_-6px_rgba(99,102,241,0.6)]"
                                        >
                                            <Link href={href}>
                                                <NavIcon name={item.key} className="h-4 w-4" />
                                                <span className="text-sm">{messages[item.key]}</span>
                                            </Link>
                                        </SidebarMenuButton>
                                    </SidebarMenuItem>
                                );
                            })}
                        </SidebarMenu>
                    </SidebarGroupContent>
                </SidebarGroup>

                <SidebarGroup className="mt-auto">
                    <SidebarGroupContent>
                        <SidebarMenu>
                            <SidebarMenuItem>
                                <SidebarMenuButton
                                    asChild
                                    tooltip={messages.settings}
                                    className="h-9 rounded-lg text-slate-300 hover:bg-white/5 hover:text-white"
                                >
                                    <Link href={productPath(product, "settings")}>
                                        <Settings className="h-4 w-4" />
                                        <span className="text-sm">{messages.settings}</span>
                                    </Link>
                                </SidebarMenuButton>
                            </SidebarMenuItem>
                        </SidebarMenu>
                    </SidebarGroupContent>
                </SidebarGroup>
            </SidebarContent>

            <SidebarFooter className="p-3 group-data-[collapsible=icon]:p-1.5">
                {/* The ONE profile affordance (the top-bar avatar was removed 2026-07-13):
                    identity + appearance · language · product · settings · sign out. */}
                <ProfileMenu variant="sidebar" />
            </SidebarFooter>
            <SidebarRail />
        </Sidebar>
    );
}

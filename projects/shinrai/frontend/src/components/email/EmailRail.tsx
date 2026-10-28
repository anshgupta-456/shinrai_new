"use client";

/**
 * EmailRail.tsx — the sidebar's Email context (A6).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * On the Email route the product rail becomes a WORK QUEUE. That is the whole
 * reframe: the sidebar stops asking "which folder?" and starts answering "what
 * needs me?". A "Back to workspace" link keeps the product nav one click away.
 *
 * EVERY COUNT IS REAL. The design mock carried placeholder numbers (10, 3, 4…);
 * here each one is counted deterministically on the BE:
 *   • work buckets → the classifier's own tallies (briefing.counts)
 *   • Meetings     → threads with an extracted calendar candidate
 *   • Tasks        → threads that produced an Action
 *   • labels       → the mailbox's real user labels
 * A bucket we cannot count is not shown, because a fabricated badge is worse
 * than a missing one.
 *
 * Collapse-safe: every row passes `tooltip`, so the rail stays usable at 3rem.
 */
import Link from "next/link";
import { ChevronLeft, Circle, Inbox, Mail, PenLine, Send } from "lucide-react";
import {
    SidebarGroup,
    SidebarGroupContent,
    SidebarGroupLabel,
    SidebarMenu,
    SidebarMenuButton,
    SidebarMenuItem,
} from "@/components/shadcn/sidebar";
import {
    setEmailBucket,
    useEmailBucket,
    type EmailBucket,
    type WorkBucket,
} from "@/lib/email-view";
import type { GmailLabel } from "@/lib/coreClient";

const RAIL_BTN =
    "h-9 rounded-lg text-slate-300 hover:bg-white/5 hover:text-white data-[active=true]:bg-indigo-600 data-[active=true]:text-white data-[active=true]:font-semibold data-[active=true]:shadow-[0_6px_20px_-6px_rgba(99,102,241,0.6)]";

type Loc = "en" | "ja";
const tr = (l: Loc, en: string, ja: string) => (l === "ja" ? ja : en);

const WORK: { key: WorkBucket; en: string; ja: string; tone?: string }[] = [
    { key: "needs-reply", en: "Needs Reply", ja: "要返信" },
    { key: "urgent", en: "Urgent", ja: "緊急", tone: "text-rose-400" },
    { key: "waiting-on", en: "Waiting On", ja: "返信待ち", tone: "text-amber-400" },
    { key: "approvals", en: "Approvals", ja: "承認" },
    { key: "finance", en: "Finance", ja: "金融・お支払い", tone: "text-emerald-400" },
    { key: "security", en: "Security", ja: "セキュリティ", tone: "text-sky-400" },
    { key: "meetings", en: "Meetings", ja: "会議" },
    { key: "tasks", en: "Tasks", ja: "タスク" },
    { key: "team-updates", en: "Team Updates", ja: "チーム更新" },
    { key: "newsletters", en: "Newsletters", ja: "ニュースレター", tone: "text-slate-500" },
    { key: "fyi", en: "FYI", ja: "参考" },
];

/** Lucide glyphs for the buckets NavIcon has no entry for. */
import { AlarmClock, Hourglass, Info, Landmark, ListTodo, Newspaper, Reply, ShieldCheck, Users } from "lucide-react";
const WORK_GLYPH: Record<WorkBucket, typeof Reply> = {
    "needs-reply": Reply,
    urgent: AlarmClock,
    "waiting-on": Hourglass,
    approvals: Inbox,
    finance: Landmark,
    security: ShieldCheck,
    meetings: Users,
    tasks: ListTodo,
    "team-updates": Users,
    newsletters: Newspaper,
    fyi: Info,
};

function RailItem({
    icon,
    title,
    count,
    active,
    onClick,
}: {
    icon: React.ReactNode;
    title: string;
    count?: number;
    active?: boolean;
    onClick: () => void;
}) {
    return (
        <SidebarMenuItem>
            <SidebarMenuButton className={RAIL_BTN} isActive={active} onClick={onClick} tooltip={title}>
                {icon}
                <span className="text-sm">{title}</span>
                {count !== undefined && (
                    <span className={`ml-auto text-[11px] ${active ? "text-indigo-100" : "text-slate-500"}`}>
                        {count}
                    </span>
                )}
            </SidebarMenuButton>
        </SidebarMenuItem>
    );
}

function RailGroup({ label, children }: { label: string; children: React.ReactNode }) {
    return (
        <SidebarGroup>
            <SidebarGroupLabel className="text-[10px] font-semibold tracking-[0.18em] text-slate-500">
                {label}
            </SidebarGroupLabel>
            <SidebarGroupContent>
                <SidebarMenu>{children}</SidebarMenu>
            </SidebarGroupContent>
        </SidebarGroup>
    );
}

export function EmailRail({
    locale,
    homeHref,
    counts,
    unreadCount,
    totalCount,
    labels,
}: {
    locale: Loc;
    homeHref: string;
    /** Real per-bucket counts, keyed by EmailBucket id. Missing = not countable. */
    counts: Partial<Record<string, number>>;
    unreadCount: number;
    totalCount: number;
    labels: GmailLabel[];
}) {
    const bucket = useEmailBucket();
    const pick = (b: EmailBucket) => () => setEmailBucket(b);

    return (
        <>
            <SidebarGroup className="pb-0">
                <SidebarGroupContent>
                    <SidebarMenu>
                        <SidebarMenuItem>
                            <SidebarMenuButton
                                asChild
                                className="h-8 rounded-lg text-slate-400 hover:bg-white/5 hover:text-white"
                                tooltip={tr(locale, "Back to workspace", "ワークスペースへ戻る")}
                            >
                                <Link href={homeHref}>
                                    <ChevronLeft className="h-4 w-4 shrink-0" />
                                    <span className="text-xs tracking-wide">
                                        {tr(locale, "Back to workspace", "ワークスペースへ戻る")}
                                    </span>
                                </Link>
                            </SidebarMenuButton>
                        </SidebarMenuItem>
                    </SidebarMenu>
                </SidebarGroupContent>
            </SidebarGroup>

            <RailGroup label={tr(locale, "WORK QUEUE", "作業キュー")}>
                {WORK.map((w) => {
                    const n = counts[w.key];
                    // Hide a bucket that is genuinely empty, but keep the one the
                    // user is standing in so the selection never vanishes.
                    if ((n ?? 0) === 0 && bucket !== w.key) return null;
                    const Glyph = WORK_GLYPH[w.key];
                    const active = bucket === w.key;
                    return (
                        <RailItem
                            key={w.key}
                            active={active}
                            onClick={pick(w.key)}
                            icon={<Glyph className={`h-4 w-4 shrink-0 ${active ? "" : w.tone ?? ""}`} />}
                            title={tr(locale, w.en, w.ja)}
                            {...(n !== undefined ? { count: n } : {})}
                        />
                    );
                })}
            </RailGroup>

            <RailGroup label={tr(locale, "VIEWS", "ビュー")}>
                <RailItem
                    active={bucket === "unread"}
                    onClick={pick("unread")}
                    icon={<Mail className="h-4 w-4 shrink-0" />}
                    title={tr(locale, "All Unread", "未読すべて")}
                    count={unreadCount}
                />
                <RailItem
                    active={bucket === "all"}
                    onClick={pick("all")}
                    icon={<Inbox className="h-4 w-4 shrink-0" />}
                    title={tr(locale, "All Threads", "すべて")}
                    count={totalCount}
                />
                <RailItem
                    active={bucket === "sent"}
                    onClick={pick("sent")}
                    icon={<Send className="h-4 w-4 shrink-0" />}
                    title={tr(locale, "Sent", "送信済み")}
                />
                <RailItem
                    active={bucket === "drafts"}
                    onClick={pick("drafts")}
                    icon={<PenLine className="h-4 w-4 shrink-0" />}
                    title={tr(locale, "Drafts", "下書き")}
                />
                {/* `Starred` and `Archive` are omitted: neither is wired to a real
                    read on the BE, and a nav item that does nothing is worse than
                    an absent one. */}
            </RailGroup>

            {labels.length > 0 && (
                <RailGroup label={tr(locale, "LABELS", "ラベル")}>
                    {labels.slice(0, 12).map((l) => (
                        <RailItem
                            key={l.id}
                            active={bucket === `label:${l.id}`}
                            onClick={pick(`label:${l.id}` as EmailBucket)}
                            icon={<Circle className="h-3 w-3 shrink-0 text-sky-400" strokeWidth={3} />}
                            title={l.name}
                        />
                    ))}
                </RailGroup>
            )}
        </>
    );
}

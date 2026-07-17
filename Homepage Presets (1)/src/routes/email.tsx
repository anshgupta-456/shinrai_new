import { createFileRoute } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  Inbox, Star, Send, Archive, Trash2, Tag, Paperclip, Sparkles,
  Search, ChevronDown, ArrowUpRight, Reply, Forward, MoreHorizontal,
} from "lucide-react";
import { SiGmail } from "react-icons/si";

export const Route = createFileRoute("/email")({ component: EmailPage });

const threads = [
  { from: "Arjun Mehta", initials: "AM", subject: "Re: Budget sign-off — final numbers", preview: "Confirming ¥42.8M ceiling. Please treat 12 FTE as the hard hiring limit until Oct 1.", time: "9:42", tag: "Finance", tagColor: "bg-emerald-50 text-emerald-700", unread: true, star: true },
  { from: "Sana Ito", initials: "SI", subject: "Design review deck — v4", preview: "Attaching the latest deck for tomorrow's review. Two open questions on the settings flow.", time: "9:10", tag: "Product", tagColor: "bg-sky-50 text-sky-700", unread: true },
  { from: "Kenji Sato", initials: "KS", subject: "Vendor renewal — Datadog", preview: "Renewal date is Aug 12. Want me to negotiate the same 18% discount as last year?", time: "8:31", tag: "Ops", tagColor: "bg-amber-50 text-amber-700" },
  { from: "HR Team", initials: "HR", subject: "July 2026 payroll summary", preview: "Payroll processed. 3 exceptions attached, please review by Friday.", time: "Yesterday", tag: "HR", tagColor: "bg-rose-50 text-rose-700" },
  { from: "Notion", initials: "N", subject: "Weekly digest — 4 pages updated", preview: "Roadmap, Q3 Planning, Vendor list, and 1 more page were edited this week.", time: "Yesterday", tag: "Digest", tagColor: "bg-slate-100 text-slate-600" },
];

function EmailPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Email · メール"
        title="Inbox, quieted."
        subtitle="Only what needs you today. Everything else is triaged, tagged, and waiting."
        right={
          <div className="hidden shrink-0 flex-col items-end gap-2 md:flex">
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs text-slate-600 shadow-sm">
              <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />
              Gmail · connected
            </div>
            <div className="text-[11px] text-slate-400">Last synced 2m ago</div>
          </div>
        }
        accent={
          <div className="mt-4 flex flex-wrap gap-2">
            <Stat label="Needs reply" count="5" tone="text-rose-600 bg-rose-50" />
            <Stat label="Waiting on" count="8" tone="text-amber-600 bg-amber-50" />
            <Stat label="FYI" count="24" tone="text-slate-600 bg-slate-100" />
            <Stat label="Auto-archived" count="61" tone="text-emerald-700 bg-emerald-50" />
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <aside className="col-span-12 lg:col-span-2">
          <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-3 shadow-sm backdrop-blur">
            <button className="mb-3 flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2 text-sm font-medium text-white shadow-md hover:bg-indigo-700">
              <Sparkles className="h-4 w-4" /> Compose with AI
            </button>
            <NavItem icon={<Inbox className="h-4 w-4" />} label="Inbox" count="12" active />
            <NavItem icon={<Star className="h-4 w-4" />} label="Starred" count="3" />
            <NavItem icon={<Send className="h-4 w-4" />} label="Sent" />
            <NavItem icon={<Archive className="h-4 w-4" />} label="Archive" />
            <NavItem icon={<Trash2 className="h-4 w-4" />} label="Trash" />
            <div className="mt-4 mb-1 px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">Labels</div>
            <NavItem icon={<Tag className="h-4 w-4 text-emerald-500" />} label="Finance" />
            <NavItem icon={<Tag className="h-4 w-4 text-sky-500" />} label="Product" />
            <NavItem icon={<Tag className="h-4 w-4 text-amber-500" />} label="Ops" />
            <NavItem icon={<Tag className="h-4 w-4 text-rose-500" />} label="HR" />
          </div>
        </aside>

        <section className="col-span-12 lg:col-span-5">
          <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                <Inbox className="h-4 w-4" /> Inbox
                <span className="rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">12</span>
              </div>
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Search className="h-3.5 w-3.5" />
                <span>Filter</span>
                <ChevronDown className="h-3.5 w-3.5" />
              </div>
            </div>
            <ul className="divide-y divide-slate-100">
              {threads.map((t, i) => (
                <li key={i} className={`group flex gap-3 px-4 py-3 transition hover:bg-slate-50/70 ${i === 0 ? "bg-indigo-50/40" : ""}`}>
                  <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-rose-100 text-xs font-semibold text-indigo-900">
                    {t.initials}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between">
                      <span className={`truncate text-sm ${t.unread ? "font-semibold text-slate-900" : "text-slate-600"}`}>{t.from}</span>
                      <span className="text-[11px] text-slate-400">{t.time}</span>
                    </div>
                    <div className={`truncate text-sm ${t.unread ? "text-slate-800" : "text-slate-600"}`}>{t.subject}</div>
                    <div className="mt-0.5 flex items-center gap-2">
                      <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-medium ${t.tagColor}`}>{t.tag}</span>
                      <span className="truncate text-xs text-slate-500">{t.preview}</span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="col-span-12 lg:col-span-5">
          <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="border-b border-slate-100 p-5">
              <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-wider text-emerald-700">
                <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 font-medium">Finance</span>
                <span className="text-slate-400">Priority · needs reply today</span>
              </div>
              <h2 className="font-serif text-xl text-slate-900">Re: Budget sign-off — final numbers</h2>
              <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
                <div className="grid h-7 w-7 place-items-center rounded-full bg-indigo-100 text-[11px] font-semibold text-indigo-900">AM</div>
                <div>
                  <div className="text-slate-700">Arjun Mehta <span className="text-slate-400">&lt;arjun@shinrai.co&gt;</span></div>
                  <div className="text-[11px]">to you · Jul 12, 09:42</div>
                </div>
              </div>
            </div>

            <div className="rounded-none border-b border-slate-100 bg-gradient-to-br from-indigo-50/50 via-white to-rose-50/40 p-5">
              <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-indigo-600">
                <Sparkles className="h-3.5 w-3.5" /> AI summary
              </div>
              <p className="text-sm text-slate-700">
                Arjun confirms the <b>¥42.8M Q3 cap</b> and a <b>hard 12-FTE hiring limit</b> until Oct 1.
                He needs your acknowledgement before end of day.
              </p>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {["Acknowledge", "Ask about overflow process", "Loop in finance"].map((c) => (
                  <button key={c} className="rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-[11px] text-indigo-700 hover:bg-indigo-50">
                    {c}
                  </button>
                ))}
              </div>
            </div>

            <div className="p-5 text-sm leading-relaxed text-slate-700">
              <p>Hi Hiroshi,</p>
              <p className="mt-3">
                Confirming <b>¥42.8M</b> ceiling for Q3. Please treat <b>12 FTE</b> as the
                hard hiring limit until Oct 1. Any overflow needs to route through
                the exec committee — I've attached the intake form.
              </p>
              <p className="mt-3">Thanks,<br/>Arjun</p>
              <div className="mt-4 flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                <Paperclip className="h-3.5 w-3.5" /> overflow-intake.pdf · 214 KB
              </div>
            </div>

            <div className="flex items-center gap-2 border-t border-slate-100 p-3">
              <button className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm text-white hover:bg-indigo-700">
                <Reply className="h-3.5 w-3.5" /> Reply
              </button>
              <button className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                <Forward className="h-3.5 w-3.5" /> Forward
              </button>
              <button className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                <Archive className="h-3.5 w-3.5" /> Archive
              </button>
              <button className="ml-auto rounded-lg p-1.5 hover:bg-slate-100"><MoreHorizontal className="h-4 w-4 text-slate-500" /></button>
            </div>
          </div>
        </section>
      </div>
    </AppShell>
  );
}

function Stat({ label, count, tone }: { label: string; count: string; tone: string }) {
  return (
    <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs shadow-sm">
      <span className={`grid h-5 min-w-5 place-items-center rounded-full px-1 text-[11px] font-semibold ${tone}`}>{count}</span>
      <span className="text-slate-600">{label}</span>
    </div>
  );
}

function NavItem({ icon, label, count, active }: { icon: React.ReactNode; label: string; count?: string; active?: boolean }) {
  return (
    <button className={`flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-sm ${active ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-50"}`}>
      <span className="flex items-center gap-2">{icon}{label}</span>
      {count && <span className="text-[11px] text-slate-400">{count}</span>}
    </button>
  );
}
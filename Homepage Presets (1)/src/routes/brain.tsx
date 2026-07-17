import { createFileRoute } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  Brain, Search, Sparkles, FileText, Mail, Video, Database,
  Filter, ArrowUpRight, Quote, Clock, Star, Link2,
} from "lucide-react";
import { SiGmail, SiGooglecalendar, SiNotion, SiGoogledrive, SiGooglemeet } from "react-icons/si";

export const Route = createFileRoute("/brain")({ component: BrainPage });

function BrainPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Brain · 記憶"
        title={"Ask your second brain"}
        subtitle="Search company documents, mail, meetings, and durable memory — every answer cites its source."
        accent={
          <div className="mt-5 max-w-2xl">
            <div className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white/90 p-2 pl-4 shadow-sm">
              <Sparkles className="h-4 w-4 text-indigo-500" />
              <input
                className="flex-1 bg-transparent text-sm outline-none placeholder:text-slate-400"
                defaultValue="What did we decide about the Q3 budget for the platform team?"
              />
              <button className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700">
                <ArrowUpRight className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {["Last 30 days", "Only my meetings", "Docs + Notion", "Include memory"].map((c) => (
                <button key={c} className="rounded-full border border-slate-200 bg-white/70 px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">
                  {c}
                </button>
              ))}
            </div>
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 space-y-4 lg:col-span-8">
          {/* Synthesized answer */}
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
              <Sparkles className="h-3.5 w-3.5" /> Synthesized answer
            </div>
            <p className="font-serif text-lg leading-relaxed text-slate-800">
              The platform team's Q3 budget was capped at <span className="rounded bg-amber-100/60 px-1 text-slate-900">¥42.8M</span>,
              a 6% increase over Q2. Hiring is frozen at 12 FTE; infra spend moved from
              on-prem to managed services after the Jul 2 architecture review.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Citation n={1} icon={<SiNotion className="h-3.5 w-3.5 text-slate-800" />} label="Q3 Planning · Notion" />
              <Citation n={2} icon={<SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />} label="Re: Budget sign-off — Arjun" />
              <Citation n={3} icon={<SiGooglemeet className="h-3.5 w-3.5 text-[#00897B]" />} label="Architecture Review · Jul 2" />
              <Citation n={4} icon={<Database className="h-3.5 w-3.5 text-violet-600" />} label="Memory · budget-caps" />
            </div>
          </section>

          {/* Source evidence tabs */}
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
              <nav className="flex gap-6 text-sm">
                <TabItem active>All sources <span className="ml-1 rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">14</span></TabItem>
                <TabItem>Documents <span className="ml-1 text-slate-400">6</span></TabItem>
                <TabItem>Mail <span className="ml-1 text-slate-400">4</span></TabItem>
                <TabItem>Meetings <span className="ml-1 text-slate-400">3</span></TabItem>
                <TabItem>Memory <span className="ml-1 text-slate-400">1</span></TabItem>
              </nav>
              <button className="flex items-center gap-1 pb-3 text-sm text-slate-500">
                <Filter className="h-3.5 w-3.5" /> Filter
              </button>
            </div>
            <ul className="divide-y divide-slate-100">
              <Evidence
                icon={<SiNotion className="h-4 w-4 text-slate-800" />}
                kind="Notion doc"
                title="Q3 Platform Planning — v3"
                snippet="…final cap agreed at ¥42.8M (see line 14). Hiring frozen at 12 FTE for the quarter; overflow requests route to the exec committee…"
                meta="Updated 3d ago · by Arjun Mehta"
                score={0.94}
              />
              <Evidence
                icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />}
                kind="Email"
                title="Re: Budget sign-off — final numbers"
                snippet="…confirming ¥42.8M ceiling. Please treat 12 FTE as the hard hiring limit until Oct 1…"
                meta="Arjun Mehta → you · Jul 6"
                score={0.91}
              />
              <Evidence
                icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />}
                kind="Meeting transcript"
                title="Architecture Review — 02 Jul"
                snippet="Hiroshi: 'let's move the observability stack off on-prem before we lock the budget.' Arjun: 'agreed, we'll book it as managed services…'"
                meta="46 min · 8 attendees · transcript available"
                score={0.87}
              />
              <Evidence
                icon={<Database className="h-4 w-4 text-violet-600" />}
                kind="Durable memory"
                title="Rule · budget-caps"
                snippet="Platform budget caps must be recorded within 24h of any exec-committee decision, and mirrored to the finance workbook."
                meta="Written by you · pinned"
                score={0.82}
              />
              <Evidence
                icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />}
                kind="Spreadsheet"
                title="FY26 · Platform.xlsx · sheet 'Q3'"
                snippet="Row 14 — total operating: 42,800,000 JPY. Delta vs Q2: +6.1%."
                meta="Owner: Finance · viewed 1d ago"
                score={0.78}
              />
            </ul>
          </section>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-4">
          <Panel title="Memory jar" icon={<Database className="h-4 w-4 text-violet-500" />}>
            <MemChip label="budget-caps" body="Cap decisions must be logged within 24h." />
            <MemChip label="meeting-notes" body="All exec meetings get a 3-bullet TL;DR." />
            <MemChip label="tone" body="Reply in the sender's language by default." />
            <button className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500">
              Add a memory <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </Panel>

          <Panel title="Connected sources" icon={<Link2 className="h-4 w-4 text-slate-500" />}>
            <Source icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />} name="Gmail" stat="12,480 msgs · indexed 2m ago" />
            <Source icon={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} name="Calendar" stat="420 events · indexed 5m ago" />
            <Source icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />} name="Meet" stat="86 transcripts" />
            <Source icon={<SiNotion className="h-4 w-4 text-slate-800" />} name="Notion" stat="1,204 pages" />
            <Source icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />} name="Drive" stat="3,910 files" />
          </Panel>

          <Panel title="Recent asks" icon={<Clock className="h-4 w-4 text-slate-500" />}>
            <RecentAsk q="Who owns the vendor renewal for Datadog?" />
            <RecentAsk q="Summarise last week's exec meetings." />
            <RecentAsk q="Draft a reply to the finance audit request." />
          </Panel>

          <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 text-center">
            <Quote className="mx-auto mb-1 h-4 w-4 text-indigo-400" />
            <p className="font-serif text-base italic text-slate-700">"Knowledge is silver, memory is gold."</p>
          </div>
        </aside>
      </div>
    </AppShell>
  );
}

function Citation({ n, icon, label }: { n: number; icon: React.ReactNode; label: string }) {
  return (
    <button className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:border-indigo-200 hover:bg-indigo-50/40">
      <span className="grid h-4 w-4 place-items-center rounded-full bg-indigo-600 text-[9px] font-semibold text-white">{n}</span>
      {icon}
      {label}
    </button>
  );
}

function Evidence({ icon, kind, title, snippet, meta, score }: { icon: React.ReactNode; kind: string; title: string; snippet: string; meta: string; score: number }) {
  return (
    <li className="group flex gap-3 px-5 py-4 transition hover:bg-slate-50/60">
      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          <span className="font-medium uppercase tracking-wider">{kind}</span>
          <span>·</span>
          <span>{meta}</span>
        </div>
        <div className="mt-0.5 text-sm font-semibold text-slate-800">{title}</div>
        <p className="mt-1 text-sm text-slate-600">{snippet}</p>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
          {Math.round(score * 100)}% match
        </span>
        <button className="text-slate-300 group-hover:text-amber-400"><Star className="h-4 w-4" /></button>
      </div>
    </li>
  );
}

function TabItem({ children, active }: { children: React.ReactNode; active?: boolean }) {
  return (
    <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
      <span className="inline-flex items-center gap-1">{children}</span>
      {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
    </button>
  );
}

function Panel({ title, icon, children }: { title: string; icon?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">{icon}{title}</div>
      <div className="space-y-2">{children}</div>
    </div>
  );
}

function MemChip({ label, body }: { label: string; body: string }) {
  return (
    <div className="rounded-xl border border-violet-100 bg-violet-50/40 p-3">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-violet-700">{label}</div>
      <p className="mt-0.5 text-sm text-slate-700">{body}</p>
    </div>
  );
}

function Source({ icon, name, stat }: { icon: React.ReactNode; name: string; stat: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
      <div className="flex items-center gap-2 text-sm text-slate-700">{icon}{name}</div>
      <div className="text-[11px] text-slate-400">{stat}</div>
    </div>
  );
}

function RecentAsk({ q }: { q: string }) {
  return (
    <button className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-sm text-slate-600 hover:bg-slate-50">
      <Search className="mt-0.5 h-3.5 w-3.5 text-slate-400" />
      <span className="line-clamp-1">{q}</span>
    </button>
  );
}
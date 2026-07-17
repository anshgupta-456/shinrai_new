import { createFileRoute } from "@tanstack/react-router";
import {
  Search, Bell, ChevronDown, Sparkles, Calendar,
  CheckCircle2, Star, Plus, Flag, Pencil, Sun, Wind,
  Coffee, Moon, ArrowUpRight, Quote, MessageSquare,
} from "lucide-react";
import { SiGmail, SiGooglecalendar, SiNotion, SiGoogledrive, SiGooglemeet } from "react-icons/si";
import bgJapan from "@/assets/bg-japan.jpg";
import { SidebarProvider } from "@/components/ui/sidebar";
import { AppSidebar } from "@/components/app-sidebar";

export const Route = createFileRoute("/")({
  component: Index,
});

function Index() {
  const completed = 4;
  const total = 12;
  const pct = Math.round((completed / total) * 100);
  return (
    <SidebarProvider style={{ "--sidebar-width": "16rem" } as React.CSSProperties}>
      <AppSidebar />
      <div className="relative min-h-screen w-full overflow-hidden bg-[#f6f8fc] text-slate-800">
        <div
          className="pointer-events-none absolute inset-0 bg-cover bg-center bg-no-repeat opacity-[0.18]"
          style={{ backgroundImage: `url(${bgJapan})` }}
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/60 via-white/40 to-white" />
        {/* soft ambient blobs */}
        <div className="pointer-events-none absolute -top-40 -left-32 h-96 w-96 rounded-full bg-sky-200/40 blur-3xl" />
        <div className="pointer-events-none absolute top-1/3 -right-40 h-96 w-96 rounded-full bg-rose-200/30 blur-3xl" />
        <div className="pointer-events-none absolute bottom-0 left-1/3 h-80 w-80 rounded-full bg-amber-100/40 blur-3xl" />

        <div className="relative mx-auto max-w-7xl px-6 py-5">
          <header className="mb-8 flex items-center justify-between gap-6">
            <div className="relative w-full max-w-xl">
              <Search className="absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                placeholder="Search across mail, calendar, files, meetings, and more…"
                className="w-full rounded-full border border-slate-200/70 bg-white/80 py-2.5 pl-11 pr-16 text-sm shadow-sm outline-none backdrop-blur placeholder:text-slate-400 focus:border-slate-300"
              />
              <kbd className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-500">
                ⌘K
              </kbd>
            </div>
            <div className="flex items-center gap-3">
              <div className="hidden items-center gap-2 rounded-full border border-slate-200/70 bg-white/70 px-3 py-1.5 text-xs text-slate-600 shadow-sm backdrop-blur md:flex">
                <Sun className="h-3.5 w-3.5 text-amber-500" />
                <span className="font-medium">18°</span>
                <span className="text-slate-300">·</span>
                <span>Tokyo, clear</span>
              </div>
              <button className="relative rounded-full p-2 hover:bg-slate-100">
                <Bell className="h-5 w-5 text-slate-600" />
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-red-500" />
              </button>
              <div className="flex items-center gap-1 rounded-full bg-white pl-0.5 pr-2 shadow-sm ring-1 ring-slate-200">
                <div className="grid h-8 w-8 place-items-center rounded-full bg-indigo-900 text-xs font-semibold text-white">
                  HY
                </div>
                <ChevronDown className="h-4 w-4 text-slate-500" />
              </div>
            </div>
          </header>

          <div className="grid grid-cols-12 gap-6">
            <main className="col-span-12 space-y-5 lg:col-span-8">
              <section className="relative overflow-hidden rounded-3xl border border-slate-200/70 bg-white/80 p-7 shadow-[0_20px_60px_-30px_rgba(30,41,90,0.35)] backdrop-blur">
                <div
                  className="pointer-events-none absolute inset-0 bg-no-repeat opacity-70"
                  style={{
                    backgroundImage: `url(${bgJapan})`,
                    backgroundSize: "100% 100%",
                    backgroundPosition: "center",
                  }}
                />
                <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-white via-white/60 to-white/10" />
                <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/40 via-transparent to-white/70" />
                <div className="relative flex items-start justify-between gap-6">
                  <div className="min-w-0">
                    <div className="mb-3 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">
                      <Sun className="h-3.5 w-3.5 text-amber-400" />
                      Thursday · July 9
                    </div>
                    <h1 className="font-serif text-4xl leading-tight text-slate-900">
                      Good morning, <span className="italic text-indigo-900/90">Hiroshi</span>
                    </h1>
                    <p className="mt-1.5 text-sm text-slate-400">おはようございます、山本さん</p>
                    <div className="mt-5 flex max-w-md items-center gap-2 rounded-2xl border border-amber-100 bg-amber-50/60 px-3.5 py-2.5 text-xs text-amber-900/80">
                      <Quote className="h-3.5 w-3.5 shrink-0 text-amber-500" />
                      <span className="italic">"The quieter you become, the more you can hear."</span>
                    </div>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-3">
                    <ProgressRing pct={pct} completed={completed} total={total} />
                  </div>
                </div>
              </section>

              <section className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-200/70 bg-white/80 p-4 shadow-sm backdrop-blur md:grid-cols-4">
                <StatCard icon={<TorriIcon />} tint="bg-red-50" count="3" label="Overdue" />
                <StatCard icon={<LanternIcon />} tint="bg-amber-50" count="5" label="Due Today" />
                <StatCard icon={<KoiIcon />} tint="bg-sky-50" count="7" label="Follow-ups" />
                <StatCard icon={<BambooIcon />} tint="bg-emerald-50" count="12" label="Open Loops" />
              </section>

              <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
                <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
                  <nav className="flex gap-6 text-sm">
                    <TabItem active>Today</TabItem>
                    <TabItem>All</TabItem>
                    <TabItem badge="3">Overdue</TabItem>
                    <TabItem>Follow-ups</TabItem>
                    <TabItem>Recurring</TabItem>
                  </nav>
                  <button className="flex items-center gap-1 pb-3 text-sm text-slate-500">
                    All Sources <ChevronDown className="h-4 w-4" />
                  </button>
                </div>
                <ul className="divide-y divide-slate-100">
                  <TaskRow title="Prepare roadmap deck for budget meeting" tag={{ label: "Task", color: "bg-indigo-50 text-indigo-600" }} source={<SiGmail className="h-4 w-4 text-[#EA4335]" />} time="10:00 AM" dot="bg-red-500" />
                  <TaskRow title="Reply to Arjun about Q2 proposal" tag={{ label: "Follow-up", color: "bg-orange-50 text-orange-600" }} source={<SiGmail className="h-4 w-4 text-[#EA4335]" />} time="11:30 AM" dot="bg-amber-500" />
                  <TaskRow title="Design review with team" tag={{ label: "Calendar Prep", color: "bg-sky-50 text-sky-600" }} source={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} time="2:00 PM" dot="bg-blue-500" />
                  <TaskRow title="Submit feedback on marketing doc" tag={{ label: "Deadline", color: "bg-rose-50 text-rose-600" }} source={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />} time="Tomorrow" />
                  <TaskRow title="Weekly metrics summary" tag={{ label: "Recurring", color: "bg-violet-50 text-violet-600" }} source={<SiNotion className="h-4 w-4 text-slate-800" />} time="Fri, 30 May" />
                </ul>
                <div className="flex items-center justify-between px-5 py-3 text-sm text-slate-500">
                  <button className="flex items-center gap-2 hover:text-slate-700">
                    <Plus className="h-4 w-4" /> Add a task…
                  </button>
                  <div className="flex items-center gap-3">
                    <Calendar className="h-4 w-4" />
                    <Flag className="h-4 w-4" />
                  </div>
                </div>
              </section>

              <section>
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-700">Recent from your sources</h3>
                  <a className="text-sm text-indigo-500">View all</a>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <SourceCard app="Gmail" icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />} badge="2 new" body="Arjun sent you a proposal" time="5m ago" />
                  <SourceCard app="Google Calendar" icon={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} badge="1 new" body="Design Review at 2 PM" time="10m ago" />
                  <SourceCard app="Notion" icon={<SiNotion className="h-4 w-4 text-slate-800" />} badge="3 new" body="2 tasks in Roadmap" time="15m ago" />
                  <SourceCard app="Google Drive" icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />} badge="1 new" body="Review requested on PRD" time="18m ago" />
                </div>
              </section>
            </main>

            <aside className="col-span-12 space-y-4 lg:col-span-4">
              <AskAssistant />

              <Panel title="Daily Ritual" icon={<Wind className="h-4 w-4 text-slate-500" />}>
                <RitualRow icon={<Coffee className="h-3.5 w-3.5" />} label="Morning pages" done />
                <RitualRow icon={<Wind className="h-3.5 w-3.5" />} label="2-min breathing" done />
                <RitualRow icon={<CheckCircle2 className="h-3.5 w-3.5" />} label="Plan the day" />
                <RitualRow icon={<Moon className="h-3.5 w-3.5" />} label="Evening shutdown" />
                <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full w-1/2 rounded-full bg-gradient-to-r from-emerald-400 to-sky-400" />
                </div>
                <p className="mt-1.5 text-[11px] text-slate-400">2 of 4 · streak 6 days 🌿</p>
              </Panel>

              <Panel title="Your Focus" icon={<CheckCircle2 className="h-4 w-4 text-slate-500" />}>
                <FocusItem title="Prepare roadmap deck" time="10:00 AM" color="text-red-500" />
                <FocusItem title="Reply to Arjun" time="11:30 AM" color="text-amber-500" />
                <FocusItem title="Design review" time="2:00 PM" color="text-blue-500" />
                <a className="mt-2 inline-flex items-center gap-1 text-sm text-indigo-500">
                  View full schedule <ArrowUpRight className="h-3.5 w-3.5" />
                </a>
              </Panel>

              <MoodCheck />

              <Panel title="Quick Add" icon={<Pencil className="h-4 w-4 text-slate-500" />}>
                <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2">
                  <input className="w-full text-sm outline-none placeholder:text-slate-400" placeholder="Add a task…" />
                  <button className="grid h-6 w-6 place-items-center rounded-md bg-indigo-500 text-white">
                    <Plus className="h-4 w-4" />
                  </button>
                </div>
              </Panel>

              <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 text-center">
                <div
                  className="pointer-events-none absolute inset-0 bg-cover bg-center opacity-25"
                  style={{ backgroundImage: `url(${bgJapan})` }}
                />
                <p className="relative font-serif text-lg italic text-slate-700">Breathe. You have time.</p>
                <p className="relative mt-1 text-xs text-slate-500">One thing at a time.</p>
              </div>
            </aside>
          </div>
        </div>
      </div>
    </SidebarProvider>
  );
}

function ProgressRing({ pct, completed, total }: { pct: number; completed: number; total: number }) {
  const r = 34;
  const c = 2 * Math.PI * r;
  const off = c - (pct / 100) * c;
  return (
    <div className="relative grid h-24 w-24 place-items-center">
      <svg viewBox="0 0 80 80" className="h-24 w-24 -rotate-90">
        <circle cx="40" cy="40" r={r} strokeWidth="6" className="stroke-slate-100" fill="none" />
        <circle
          cx="40" cy="40" r={r} strokeWidth="6" fill="none" strokeLinecap="round"
          stroke="url(#ringGrad)" strokeDasharray={c} strokeDashoffset={off}
        />
        <defs>
          <linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#6366f1" />
            <stop offset="100%" stopColor="#ec4899" />
          </linearGradient>
        </defs>
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="text-lg font-semibold text-slate-800">{pct}%</div>
          <div className="text-[10px] text-slate-400">{completed}/{total} done</div>
        </div>
      </div>
    </div>
  );
}

function AskAssistant() {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-gradient-to-br from-indigo-900 via-indigo-800 to-slate-900 p-5 text-white shadow-sm">
      <div className="pointer-events-none absolute -top-16 -right-10 h-40 w-40 rounded-full bg-indigo-400/25 blur-2xl" />
      <div className="pointer-events-none absolute -bottom-20 -left-10 h-40 w-40 rounded-full bg-rose-400/15 blur-3xl" />
      <div className="relative flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-[0.15em] text-indigo-200/80">
        <Sparkles className="h-3.5 w-3.5" /> Assistant
      </div>
      <p className="relative mt-3 font-serif text-xl leading-snug text-white">
        "Summarise my inbox and draft replies to anything urgent."
      </p>
      <p className="relative mt-2 text-xs text-indigo-200/70">
        Ask across mail, calendar, docs & meetings.
      </p>
      <div className="relative mt-4 flex items-center gap-2 rounded-xl bg-white/10 p-1.5 pl-3 ring-1 ring-white/10 backdrop-blur">
        <MessageSquare className="h-4 w-4 text-indigo-200/80" />
        <input
          placeholder="Ask Shinrai…"
          className="flex-1 bg-transparent text-sm text-white outline-none placeholder:text-indigo-200/60"
        />
        <button className="grid h-8 w-8 place-items-center rounded-lg bg-white text-indigo-900 shadow-md transition hover:scale-105">
          <ArrowUpRight className="h-4 w-4" />
        </button>
      </div>
      <div className="relative mt-3 flex flex-wrap gap-1.5">
        {["Today's brief", "Draft reply", "Prep for 2 PM"].map((c) => (
          <button key={c} className="rounded-full border border-white/15 bg-white/5 px-2.5 py-1 text-[11px] text-indigo-100 hover:bg-white/10">
            {c}
          </button>
        ))}
      </div>
    </div>
  );
}

function RitualRow({ icon, label, done }: { icon: React.ReactNode; label: string; done?: boolean }) {
  return (
    <div className="flex items-center gap-2.5 text-sm">
      <span className={`grid h-6 w-6 place-items-center rounded-full ${done ? "bg-emerald-100 text-emerald-600" : "bg-slate-100 text-slate-400"}`}>
        {icon}
      </span>
      <span className={done ? "text-slate-400 line-through" : "text-slate-700"}>{label}</span>
    </div>
  );
}

function MoodCheck() {
  const moods = ["😌", "🙂", "😐", "😕", "😩"];
  return (
    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
      <div className="mb-3 flex items-center justify-between">
        <div className="text-sm font-semibold text-slate-700">How's your energy?</div>
        <span className="text-[11px] text-slate-400">now</span>
      </div>
      <div className="flex items-center justify-between">
        {moods.map((m, i) => (
          <button
            key={i}
            className={`grid h-10 w-10 place-items-center rounded-full text-xl transition hover:scale-110 ${i === 1 ? "bg-gradient-to-br from-amber-100 to-rose-100 ring-2 ring-amber-300" : "hover:bg-slate-50"}`}
          >
            {m}
          </button>
        ))}
      </div>
    </div>
  );
}

function StatCard({ icon, tint, count, label }: { icon: React.ReactNode; tint: string; count: string; label: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl p-2 transition hover:bg-slate-50/70">
      <div className={`grid h-10 w-10 place-items-center rounded-full ${tint} ring-1 ring-white`}>{icon}</div>
      <div>
        <div className="text-lg font-semibold text-slate-800">{count}</div>
        <div className="text-xs text-slate-500">{label}</div>
        <a className="text-[11px] text-indigo-500">View all →</a>
      </div>
    </div>
  );
}

function TabItem({ children, active, badge }: { children: React.ReactNode; active?: boolean; badge?: string }) {
  return (
    <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
      <span className="inline-flex items-center gap-1.5">
        {children}
        {badge && <span className="rounded-full bg-red-500 px-1.5 text-[10px] text-white">{badge}</span>}
      </span>
      {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
    </button>
  );
}

function TaskRow({ title, tag, source, time, dot }: { title: string; tag: { label: string; color: string }; source: React.ReactNode; time: string; dot?: string }) {
  return (
    <li className="group flex items-center gap-4 px-5 py-3 transition hover:bg-slate-50/70">
      <input type="checkbox" className="h-4 w-4 rounded-full border-slate-300" />
      <div className="flex flex-1 items-center gap-2">
        <span className="text-sm text-slate-800">{title}</span>
        <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${tag.color}`}>{tag.label}</span>
      </div>
      <span className="grid h-6 w-6 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100">{source}</span>
      <span className="w-24 text-right text-sm text-slate-500">{time}</span>
      {dot ? <span className={`h-2 w-2 rounded-full ${dot}`} /> : <span className="w-2" />}
      <Star className="h-4 w-4 text-slate-300 transition group-hover:text-amber-400" />
    </li>
  );
}

function SourceCard({ app, icon, badge, body, time }: { app: string; icon: React.ReactNode; badge: string; body: string; time: string }) {
  return (
    <div className="group rounded-xl border border-slate-200 bg-white/80 p-3 shadow-sm backdrop-blur transition hover:-translate-y-0.5 hover:shadow-md">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-sm font-medium text-slate-700">{icon}{app}</span>
        <span className="rounded-md bg-indigo-50 px-1.5 text-[11px] text-indigo-600">{badge}</span>
      </div>
      <p className="mt-2 text-sm text-slate-600">{body}</p>
      <p className="mt-2 text-[11px] text-slate-400">{time}</p>
    </div>
  );
}

function Panel({ title, icon, children }: { title: string; icon?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
        {icon}
        {title}
      </div>
      <div className="space-y-2">{children}</div>
    </div>
  );
}

function FocusItem({ title, time, color }: { title: string; time: string; color: string }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="text-slate-700">{title}</span>
      <span className={`inline-flex items-center gap-1 font-medium ${color}`}>
        {time} <span className={`h-1.5 w-1.5 rounded-full ${color.replace("text-", "bg-")}`} />
      </span>
    </div>
  );
}

/* Custom hand-drawn Japan-themed stat icons */
function TorriIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5 text-red-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
      <path d="M3 6c3 1.5 15 1.5 18 0" />
      <path d="M2.5 8.5h19" />
      <path d="M6 8.5V20M18 8.5V20" />
      <path d="M7.5 12h9" />
    </svg>
  );
}
function LanternIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5 text-amber-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
      <path d="M12 2v2M12 20v2" />
      <rect x="6" y="5" width="12" height="14" rx="6" />
      <path d="M6 9h12M6 15h12" />
    </svg>
  );
}
function KoiIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5 text-sky-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 12c3-5 9-5 12 0-3 5-9 5-12 0Z" />
      <path d="M15 12l6-3v6l-6-3Z" />
      <circle cx="7" cy="12" r="1" fill="currentColor" />
    </svg>
  );
}
function BambooIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5 text-emerald-500" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M9 3v18M15 3v18" />
      <path d="M8 7h2M8 12h2M8 17h2M14 7h2M14 12h2M14 17h2" />
      <path d="M9 5c2-2 4-2 6 0M9 19c2 2 4 2 6 0" />
    </svg>
  );
}

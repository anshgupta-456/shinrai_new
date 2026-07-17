import { createFileRoute } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import { ChevronLeft, ChevronRight, Plus, Sparkles, MapPin, Users, Video, Clock } from "lucide-react";
import { SiGooglecalendar, SiGooglemeet } from "react-icons/si";
import React from "react";

export const Route = createFileRoute("/calendar")({ component: CalendarPage });

const days = ["Mon 07", "Tue 08", "Wed 09", "Thu 10", "Fri 11", "Sat 12", "Sun 13"];
const hours = ["8", "9", "10", "11", "12", "1", "2", "3", "4", "5", "6"];

type Event = { day: number; start: number; span: number; title: string; tone: string; icon?: React.ReactNode; where?: string };
const events: Event[] = [
  { day: 0, start: 1, span: 1, title: "Standup", tone: "bg-sky-100/80 border-sky-200 text-sky-800" },
  { day: 0, start: 3, span: 2, title: "Roadmap sync", tone: "bg-indigo-100/80 border-indigo-200 text-indigo-800", icon: <SiGooglemeet className="h-3 w-3 text-[#00897B]" /> },
  { day: 1, start: 2, span: 1, title: "1:1 · Sana", tone: "bg-rose-100/80 border-rose-200 text-rose-800" },
  { day: 1, start: 5, span: 2, title: "Vendor review", tone: "bg-amber-100/80 border-amber-200 text-amber-800", where: "Room 3-A" },
  { day: 2, start: 1, span: 1, title: "Focus block", tone: "bg-emerald-100/80 border-emerald-200 text-emerald-800" },
  { day: 2, start: 4, span: 2, title: "Design review", tone: "bg-indigo-100/80 border-indigo-200 text-indigo-800", icon: <SiGooglemeet className="h-3 w-3 text-[#00897B]" /> },
  { day: 3, start: 2, span: 1, title: "Budget sign-off", tone: "bg-rose-100/80 border-rose-200 text-rose-800" },
  { day: 3, start: 6, span: 1, title: "Coffee · Kenji", tone: "bg-amber-100/80 border-amber-200 text-amber-800" },
  { day: 4, start: 1, span: 3, title: "Offsite planning", tone: "bg-sky-100/80 border-sky-200 text-sky-800" },
];

function CalendarPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Calendar · 予定"
        title="Week of July 7"
        subtitle="A calmer week. Two focus blocks protected. One meeting suggested for a decline."
        right={
          <div className="hidden shrink-0 flex-col items-end gap-2 md:flex">
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-white/80 px-3 py-1.5 text-xs text-slate-600 shadow-sm">
              <SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" /> Google Calendar
            </div>
            <button className="flex items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-md hover:bg-indigo-700">
              <Plus className="h-3.5 w-3.5" /> New event
            </button>
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 lg:col-span-9">
          <div className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
              <div className="flex items-center gap-2">
                <button className="rounded-lg p-1 hover:bg-slate-100"><ChevronLeft className="h-4 w-4 text-slate-500" /></button>
                <div className="text-sm font-semibold text-slate-800">July 7 — July 13, 2026</div>
                <button className="rounded-lg p-1 hover:bg-slate-100"><ChevronRight className="h-4 w-4 text-slate-500" /></button>
              </div>
              <div className="flex items-center gap-1 rounded-lg border border-slate-200 p-0.5 text-xs">
                {["Day", "Week", "Month"].map((v, i) => (
                  <button key={v} className={`rounded-md px-2.5 py-1 ${i === 1 ? "bg-indigo-600 text-white" : "text-slate-500 hover:bg-slate-50"}`}>{v}</button>
                ))}
              </div>
            </div>

            <div className="grid" style={{ gridTemplateColumns: "56px repeat(7, minmax(0, 1fr))" }}>
              <div />
              {days.map((d) => (
                <div key={d} className="border-b border-slate-100 px-2 py-2 text-center text-[11px] font-medium uppercase tracking-wider text-slate-500">
                  {d}
                </div>
              ))}

              {hours.map((h, hi) => (
                <React.Fragment key={h}>
                  <div className="border-t border-slate-100 pr-2 pt-1 text-right text-[10px] text-slate-400">{h}</div>
                  {days.map((_, di) => (
                    <div key={`c-${hi}-${di}`} className="relative min-h-14 border-l border-t border-slate-100">
                      {events
                        .filter((e) => e.day === di && e.start === hi)
                        .map((e, ei) => (
                          <div
                            key={ei}
                            className={`absolute inset-x-1 top-1 rounded-lg border px-2 py-1.5 text-[11px] shadow-sm ${e.tone}`}
                            style={{ height: `calc(${e.span * 3.5}rem - 0.5rem)` }}
                          >
                            <div className="flex items-center gap-1 font-medium">{e.icon}{e.title}</div>
                            {e.where && <div className="mt-0.5 flex items-center gap-1 text-[10px] opacity-80"><MapPin className="h-2.5 w-2.5" />{e.where}</div>}
                          </div>
                        ))}
                    </div>
                  ))}
                </React.Fragment>
              ))}
            </div>
          </div>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-3">
          <div className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-gradient-to-br from-indigo-900 via-indigo-800 to-slate-900 p-5 text-white shadow-sm">
            <div className="pointer-events-none absolute -top-16 -right-10 h-40 w-40 rounded-full bg-indigo-400/25 blur-2xl" />
            <div className="mb-2 flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-indigo-200/80">
              <Sparkles className="h-3.5 w-3.5" /> Suggested
            </div>
            <p className="font-serif text-lg leading-snug">Decline the 4 PM sync on Wed — no agenda posted and Sana is out.</p>
            <div className="mt-3 flex gap-2">
              <button className="rounded-lg bg-white px-3 py-1.5 text-xs font-medium text-indigo-900">Decline politely</button>
              <button className="rounded-lg border border-white/20 px-3 py-1.5 text-xs text-white/90">Keep</button>
            </div>
          </div>

          <Panel title="Up next">
            <UpNext time="10:00" title="Roadmap sync" join />
            <UpNext time="11:30" title="1:1 with Arjun" />
            <UpNext time="14:00" title="Design review" join />
          </Panel>

          <Panel title="This week">
            <Stat icon={<Clock className="h-3.5 w-3.5 text-slate-500" />} label="In meetings" value="14h 30m" />
            <Stat icon={<Users className="h-3.5 w-3.5 text-slate-500" />} label="With people" value="22" />
            <Stat icon={<Sparkles className="h-3.5 w-3.5 text-emerald-500" />} label="Focus protected" value="6h" />
          </Panel>
        </aside>
      </div>
    </AppShell>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
      <div className="mb-3 text-sm font-semibold text-slate-700">{title}</div>
      <div className="space-y-2">{children}</div>
    </div>
  );
}
function UpNext({ time, title, join }: { time: string; title: string; join?: boolean }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
      <div>
        <div className="text-sm text-slate-700">{title}</div>
        <div className="text-[11px] text-slate-400">{time}</div>
      </div>
      {join && (
        <button className="flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-700">
          <Video className="h-3 w-3" /> Join
        </button>
      )}
    </div>
  );
}
function Stat({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="flex items-center gap-2 text-slate-600">{icon}{label}</span>
      <span className="font-semibold text-slate-800">{value}</span>
    </div>
  );
}
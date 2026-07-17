import { createFileRoute } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  Video, Sparkles, Play, FileText, CheckCircle2, Clock,
  Users, ArrowUpRight, Quote, Search,
} from "lucide-react";
import { SiGooglemeet, SiZoom } from "react-icons/si";

export const Route = createFileRoute("/meetings")({ component: MeetingsPage });

const meetings = [
  { title: "Architecture Review", when: "Jul 2 · 10:00", duration: "46m", attendees: 8, platform: "meet", tag: "Recorded", tagColor: "bg-emerald-50 text-emerald-700" },
  { title: "Q3 Roadmap Sync", when: "Jul 4 · 14:00", duration: "58m", attendees: 12, platform: "meet", tag: "Transcribed", tagColor: "bg-sky-50 text-sky-700" },
  { title: "Vendor · Datadog", when: "Jul 6 · 11:00", duration: "32m", attendees: 4, platform: "zoom", tag: "Action items", tagColor: "bg-amber-50 text-amber-700" },
  { title: "1:1 · Sana Ito", when: "Jul 8 · 09:30", duration: "25m", attendees: 2, platform: "meet", tag: "Private", tagColor: "bg-slate-100 text-slate-600" },
  { title: "Design Review v4", when: "Jul 10 · 14:00", duration: "41m", attendees: 6, platform: "meet", tag: "Recorded", tagColor: "bg-emerald-50 text-emerald-700" },
];

function MeetingsPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Meetings · 会議"
        title="Every conversation, remembered."
        subtitle="Transcripts, decisions, and action items — searchable, summarised, and linked back to your work."
        accent={
          <div className="mt-4 flex flex-wrap gap-2">
            <Chip>28 this month</Chip>
            <Chip>19 recorded</Chip>
            <Chip>47 action items · 12 open</Chip>
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 space-y-4 lg:col-span-7">
          <section className="relative overflow-hidden rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
            <div className="mb-1 flex items-center gap-2 text-[11px] uppercase tracking-wider text-indigo-500">
              <Sparkles className="h-3.5 w-3.5" /> AI recap · latest
            </div>
            <h2 className="font-serif text-xl text-slate-900">Q3 Roadmap Sync — 04 Jul</h2>
            <div className="mt-1 flex items-center gap-3 text-[11px] text-slate-500">
              <span className="inline-flex items-center gap-1"><SiGooglemeet className="h-3 w-3 text-[#00897B]" /> Meet</span>
              <span>58 min</span>
              <span>12 attendees</span>
            </div>

            <div className="mt-4 space-y-2 text-sm text-slate-700">
              <TLDR>Platform Q3 cap held at <b>¥42.8M</b>; observability moves to managed services.</TLDR>
              <TLDR>Hiring stays frozen at <b>12 FTE</b> until Oct 1; overflow through exec committee.</TLDR>
              <TLDR>Design review rescheduled to <b>Jul 10, 2 PM</b> to accommodate Sana.</TLDR>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2">
              <ActionItem owner="AM" text="Send overflow intake to platform leads" due="Jul 14" />
              <ActionItem owner="HY" text="Ack budget sign-off by EOD" due="Today" />
              <ActionItem owner="SI" text="Circulate design v4 deck" due="Jul 9" />
              <ActionItem owner="KS" text="Renegotiate Datadog renewal" due="Jul 20" done />
            </div>

            <div className="mt-4 flex items-center gap-2">
              <button className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm text-white hover:bg-indigo-700">
                <Play className="h-3.5 w-3.5" /> Play recording
              </button>
              <button className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
                <FileText className="h-3.5 w-3.5" /> Open transcript
              </button>
              <button className="ml-auto inline-flex items-center gap-1 text-sm text-indigo-500">
                Ask about this meeting <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                <Video className="h-4 w-4" /> Recent meetings
              </div>
              <div className="relative">
                <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input placeholder="Search transcripts…" className="rounded-full border border-slate-200 bg-white py-1 pl-7 pr-3 text-xs outline-none placeholder:text-slate-400 focus:border-slate-300" />
              </div>
            </div>
            <ul className="divide-y divide-slate-100">
              {meetings.map((m, i) => (
                <li key={i} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50/70">
                  <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">
                    {m.platform === "zoom"
                      ? <SiZoom className="h-4 w-4 text-[#2D8CFF]" />
                      : <SiGooglemeet className="h-4 w-4 text-[#00897B]" />}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-slate-800">{m.title}</div>
                    <div className="flex items-center gap-3 text-[11px] text-slate-500">
                      <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" />{m.when} · {m.duration}</span>
                      <span className="inline-flex items-center gap-1"><Users className="h-3 w-3" />{m.attendees}</span>
                    </div>
                  </div>
                  <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${m.tagColor}`}>{m.tag}</span>
                </li>
              ))}
            </ul>
          </section>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-5">
          <Panel title="Ask across meetings" icon={<Sparkles className="h-4 w-4 text-indigo-500" />}>
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-2 pl-3">
              <Search className="h-4 w-4 text-slate-400" />
              <input defaultValue="What did we decide about hiring in Q3?" className="flex-1 bg-transparent text-sm outline-none" />
              <button className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-600 text-white"><ArrowUpRight className="h-3.5 w-3.5" /></button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {["Decisions this week", "Blockers raised", "Who mentioned pricing"].map((c) => (
                <button key={c} className="rounded-full border border-slate-200 bg-white/70 px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">{c}</button>
              ))}
            </div>
          </Panel>

          <Panel title="Open action items" icon={<CheckCircle2 className="h-4 w-4 text-emerald-500" />}>
            <ActionRow text="Ack budget sign-off" from="Roadmap Sync" due="Today" tone="text-rose-600" />
            <ActionRow text="Circulate design deck v4" from="Design Review" due="Jul 9" tone="text-amber-600" />
            <ActionRow text="Send overflow intake" from="Roadmap Sync" due="Jul 14" tone="text-slate-500" />
          </Panel>

          <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 text-center">
            <Quote className="mx-auto mb-1 h-4 w-4 text-indigo-400" />
            <p className="font-serif text-base italic text-slate-700">"The meeting ends. The memory stays."</p>
          </div>
        </aside>
      </div>
    </AppShell>
  );
}

function Chip({ children }: { children: React.ReactNode }) {
  return <span className="rounded-full border border-slate-200 bg-white/80 px-3 py-1 text-xs text-slate-600 shadow-sm">{children}</span>;
}
function TLDR({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2">
      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
      <span>{children}</span>
    </div>
  );
}
function ActionItem({ owner, text, due, done }: { owner: string; text: string; due: string; done?: boolean }) {
  return (
    <div className={`flex items-center gap-2 rounded-lg border p-2 text-xs ${done ? "border-emerald-100 bg-emerald-50/40" : "border-slate-200 bg-white"}`}>
      <div className="grid h-6 w-6 place-items-center rounded-full bg-indigo-100 text-[10px] font-semibold text-indigo-900">{owner}</div>
      <div className="min-w-0 flex-1">
        <div className={`truncate ${done ? "text-slate-400 line-through" : "text-slate-700"}`}>{text}</div>
        <div className="text-[10px] text-slate-400">Due {due}</div>
      </div>
      {done && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />}
    </div>
  );
}
function ActionRow({ text, from, due, tone }: { text: string; from: string; due: string; tone: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
      <div className="min-w-0">
        <div className="truncate text-sm text-slate-700">{text}</div>
        <div className="text-[11px] text-slate-400">from {from}</div>
      </div>
      <span className={`text-[11px] font-medium ${tone}`}>{due}</span>
    </div>
  );
}
function Panel({ title, icon, children }: { title: string; icon?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">{icon}{title}</div>
      <div>{children}</div>
    </div>
  );
}
import { createFileRoute, Link } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  Sparkles, ArrowUpRight, Mic, Paperclip, Command, Zap, Wand2,
  Mail, Calendar, Video, FileText, CheckSquare, Brain, Quote, History, Shield,
} from "lucide-react";
import { SiGmail, SiGooglecalendar, SiGooglemeet, SiNotion, SiGoogledrive } from "react-icons/si";

export const Route = createFileRoute("/assistant")({ component: AssistantPage });

function AssistantPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Assistant · 助手"
        title="One grounded workspace, one calm assistant"
        subtitle="Mail, calendar, meetings, files, and approvals — orchestrated in a single, cited conversation."
        right={
          <div className="hidden shrink-0 items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50/70 px-3 py-1.5 text-[11px] font-medium text-emerald-700 md:inline-flex">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Grounded on your workspace
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 space-y-4 lg:col-span-8">
          {/* Conversation */}
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-6 shadow-sm backdrop-blur">
            <div className="space-y-5">
              <UserBubble text="Draft a polite reply to Arjun confirming the ¥42.8M cap and propose Thu 3pm for a 30-min review." />
              <AssistantBubble>
                <p className="font-serif text-[15px] leading-relaxed text-slate-800">
                  Here's a draft that matches your usual tone with Arjun. I've referenced the exec-committee
                  decision and offered <span className="rounded bg-amber-100/60 px-1">Thu · 15:00 JST</span> — your only
                  open 30-min block that week.
                </p>
                <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-sm text-slate-700">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">Draft · Gmail</div>
                  <div className="mt-1 font-medium text-slate-800">Re: Budget sign-off — final numbers</div>
                  <p className="mt-2">Arjun — confirming the ¥42.8M ceiling and the 12 FTE hiring limit through Oct 1. Happy to walk through the observability migration ahead of the exec sync — does Thursday 15:00 JST work for 30 min?</p>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Cite n={1} icon={<SiGmail className="h-3 w-3 text-[#EA4335]" />} label="Re: Budget sign-off" />
                  <Cite n={2} icon={<SiGooglemeet className="h-3 w-3 text-[#00897B]" />} label="Architecture Review · Jul 2" />
                  <Cite n={3} icon={<SiGooglecalendar className="h-3 w-3 text-[#4285F4]" />} label="Thu · 15:00 JST open" />
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Action icon={<SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />} label="Send reply" primary />
                  <Action icon={<SiGooglecalendar className="h-3.5 w-3.5 text-[#4285F4]" />} label="Hold Thu 15:00" />
                  <Action icon={<Wand2 className="h-3.5 w-3.5 text-indigo-500" />} label="Make it shorter" />
                  <Action icon={<Wand2 className="h-3.5 w-3.5 text-rose-500" />} label="Translate to 日本語" />
                </div>
              </AssistantBubble>
            </div>

            {/* Composer */}
            <div className="mt-6 rounded-2xl border border-slate-200 bg-white/95 p-2 pl-3 shadow-[0_10px_40px_-20px_rgba(79,70,229,0.35)]">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-500" />
                <input
                  className="flex-1 bg-transparent py-2 text-sm outline-none placeholder:text-slate-400"
                  placeholder="Ask anything — 'summarise my morning', 'reschedule the 4pm', 'find the MSA renewal clause'…"
                />
                <button className="rounded-lg p-2 text-slate-400 hover:bg-slate-100"><Paperclip className="h-4 w-4" /></button>
                <button className="rounded-lg p-2 text-slate-400 hover:bg-slate-100"><Mic className="h-4 w-4" /></button>
                <button className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700">
                  <ArrowUpRight className="h-4 w-4" />
                </button>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2">
                <Chip icon={<Mail className="h-3 w-3" />} label="Inbox context" active />
                <Chip icon={<Calendar className="h-3 w-3" />} label="Calendar" active />
                <Chip icon={<Video className="h-3 w-3" />} label="Meetings" />
                <Chip icon={<FileText className="h-3 w-3" />} label="Files" />
                <Chip icon={<Brain className="h-3 w-3" />} label="Memory" active />
                <span className="ml-auto inline-flex items-center gap-1 text-[11px] text-slate-400">
                  <Command className="h-3 w-3" /> ⌘↵ to send
                </span>
              </div>
            </div>
          </section>

          {/* Skills grid */}
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-700">
              <Zap className="h-4 w-4 text-amber-500" /> Try a skill
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <Skill icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />} title="Summarise my inbox" body="Group by thread, surface only what needs a reply." />
              <Skill icon={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} title="Protect my focus" body="Find 2× 90-min blocks this week and decline the rest." />
              <Skill icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />} title="Prep for next meeting" body="TL;DR of the last three sessions with this room." />
              <Skill icon={<CheckSquare className="h-4 w-4 text-indigo-500" />} title="Draft approvals" body="Package a request with rationale, budget, and owner." />
            </div>
          </section>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-4">
          <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
              <Sparkles className="h-3.5 w-3.5" /> Today's briefing
            </div>
            <p className="font-serif text-[15px] leading-relaxed text-slate-800">
              3 replies waiting, 1 approval overdue, and a focus window at 10:00. Say the word and I'll clear the morning.
            </p>
            <button className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-indigo-600">
              Run morning routine <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <Panel title="Grounded on" icon={<Shield className="h-4 w-4 text-emerald-500" />}>
            <Ground icon={<SiGmail className="h-4 w-4 text-[#EA4335]" />} name="Gmail" stat="Inbox · this week" />
            <Ground icon={<SiGooglecalendar className="h-4 w-4 text-[#4285F4]" />} name="Calendar" stat="Next 14 days" />
            <Ground icon={<SiGooglemeet className="h-4 w-4 text-[#00897B]" />} name="Meet" stat="Recent transcripts" />
            <Ground icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />} name="Drive" stat="Starred + shared" />
            <Ground icon={<SiNotion className="h-4 w-4 text-slate-800" />} name="Notion" stat="Cabinet workspace" />
          </Panel>

          <Panel title="Recent conversations" icon={<History className="h-4 w-4 text-slate-500" />}>
            <Recent q="Prep for the exec sync tomorrow" when="2h" />
            <Recent q="Find the Datadog renewal clause" when="Yesterday" />
            <Recent q="Draft the board pre-read summary" when="2d" />
          </Panel>

          <Link to="/brain" className="block rounded-2xl border border-slate-200 bg-white/85 p-4 text-sm text-slate-600 shadow-sm hover:border-indigo-200">
            <div className="flex items-center gap-2 text-slate-800">
              <Quote className="h-4 w-4 text-indigo-400" />
              <span className="font-serif italic">"An assistant that cites its sources earns trust."</span>
            </div>
            <div className="mt-1 text-xs text-slate-400">Read grounded answers in the Brain →</div>
          </Link>
        </aside>
      </div>
    </AppShell>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[80%] rounded-2xl rounded-tr-md bg-indigo-600 px-4 py-2.5 text-sm text-white shadow-sm">{text}</div>
    </div>
  );
}

function AssistantBubble({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-500 to-rose-400 text-white shadow-md">
        <Sparkles className="h-4 w-4" />
      </div>
      <div className="max-w-[92%] rounded-2xl rounded-tl-md border border-slate-200 bg-white/95 p-4 shadow-sm">{children}</div>
    </div>
  );
}

function Cite({ n, icon, label }: { n: number; icon: React.ReactNode; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600">
      <span className="grid h-4 w-4 place-items-center rounded-full bg-indigo-600 text-[9px] font-semibold text-white">{n}</span>
      {icon} {label}
    </span>
  );
}

function Action({ icon, label, primary }: { icon: React.ReactNode; label: string; primary?: boolean }) {
  return (
    <button className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium shadow-sm ${primary ? "bg-slate-900 text-white hover:bg-slate-800" : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"}`}>
      {icon} {label}
    </button>
  );
}

function Chip({ icon, label, active }: { icon: React.ReactNode; label: string; active?: boolean }) {
  return (
    <button className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] ${active ? "bg-indigo-50 text-indigo-600" : "bg-slate-50 text-slate-500 hover:bg-slate-100"}`}>
      {icon} {label}
    </button>
  );
}

function Skill({ icon, title, body }: { icon: React.ReactNode; title: string; body: string }) {
  return (
    <button className="group flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3 text-left transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md">
      <span className="mt-0.5 grid h-8 w-8 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">{icon}</span>
      <div className="min-w-0">
        <div className="text-sm font-semibold text-slate-800">{title}</div>
        <div className="mt-0.5 text-xs text-slate-500">{body}</div>
      </div>
      <ArrowUpRight className="ml-auto h-4 w-4 text-slate-300 group-hover:text-indigo-500" />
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

function Ground({ icon, name, stat }: { icon: React.ReactNode; name: string; stat: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-50">
      <div className="flex items-center gap-2 text-sm text-slate-700">{icon}{name}</div>
      <div className="text-[11px] text-slate-400">{stat}</div>
    </div>
  );
}

function Recent({ q, when }: { q: string; when: string }) {
  return (
    <button className="flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-sm text-slate-600 hover:bg-slate-50">
      <History className="mt-0.5 h-3.5 w-3.5 text-slate-400" />
      <span className="line-clamp-1 flex-1">{q}</span>
      <span className="text-[11px] text-slate-400">{when}</span>
    </button>
  );
}

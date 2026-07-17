import { createFileRoute } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  CheckSquare, Clock, ShieldCheck, Sparkles, ArrowUpRight, Filter,
  ThumbsUp, ThumbsDown, MessageSquare, Users,
} from "lucide-react";
import { SiGmail, SiNotion, SiGoogledrive } from "react-icons/si";

export const Route = createFileRoute("/approvals")({ component: ApprovalsPage });

function ApprovalsPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Approvals · 承認"
        title="Decide, with the context in front of you"
        subtitle="Requests come in from mail, docs, and workflows — each packaged with the rationale, budget, and owner in one calm view."
        right={
          <div className="hidden shrink-0 items-center gap-3 md:flex">
            <Stat label="Pending" value="7" tone="text-amber-600" />
            <Stat label="Today" value="3" tone="text-indigo-600" />
            <Stat label="Overdue" value="1" tone="text-rose-600" />
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 space-y-4 lg:col-span-8">
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
              <nav className="flex gap-6 text-sm">
                <Tab active>Awaiting you <span className="ml-1 rounded-full bg-indigo-50 px-1.5 text-[10px] text-indigo-600">7</span></Tab>
                <Tab>Waiting on others <span className="ml-1 text-slate-400">4</span></Tab>
                <Tab>Approved <span className="ml-1 text-slate-400">128</span></Tab>
                <Tab>Rejected <span className="ml-1 text-slate-400">12</span></Tab>
              </nav>
              <button className="flex items-center gap-1 pb-3 text-sm text-slate-500">
                <Filter className="h-3.5 w-3.5" /> Filter
              </button>
            </div>

            <div className="divide-y divide-slate-100">
              <Card
                priority="Overdue · 1d"
                priorityTone="bg-rose-50 text-rose-700"
                title="Datadog Japan — MSA renewal (¥18.4M)"
                requester="Legal · Naomi Sato"
                summary="Auto-renewal triggers Oct 14. Terms unchanged vs v3. Finance has provisioned budget."
                context={[
                  { icon: <SiNotion className="h-3.5 w-3.5 text-slate-800" />, label: "Vendor review · Q3" },
                  { icon: <SiGmail className="h-3.5 w-3.5 text-[#EA4335]" />, label: "Thread with Arjun (7 msgs)" },
                ]}
              />
              <Card
                priority="Today"
                priorityTone="bg-amber-50 text-amber-700"
                title="Platform hiring — Senior SRE (backfill)"
                requester="People Ops · Ken Watanabe"
                summary="Backfill approved in Q2 plan. Within the 12-FTE cap. Panel ready, offer at ¥12.6M base."
                context={[
                  { icon: <SiGoogledrive className="h-3.5 w-3.5 text-[#0F9D58]" />, label: "Comp benchmark sheet" },
                  { icon: <SiNotion className="h-3.5 w-3.5 text-slate-800" />, label: "Role scorecard" },
                ]}
              />
              <Card
                priority="This week"
                priorityTone="bg-indigo-50 text-indigo-700"
                title="Marketing spend — Autumn campaign (¥6.2M)"
                requester="Brand · Aiko Tanaka"
                summary="Two channels (print + LinkedIn). Expected reach 1.2M. Guardrail: pause if CPL > ¥2,400."
                context={[
                  { icon: <SiGoogledrive className="h-3.5 w-3.5 text-[#0F9D58]" />, label: "Campaign brief" },
                ]}
              />
            </div>
          </section>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-4">
          <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
              <Sparkles className="h-3.5 w-3.5" /> Assistant recommends
            </div>
            <p className="font-serif text-[15px] leading-relaxed text-slate-800">
              Approve the Datadog renewal today — it matches your last three vendor decisions and stays within the Q3 cap.
            </p>
            <button className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-indigo-600">
              Review reasoning <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <Panel title="Policy checks" icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />}>
            <Policy ok label="Budget within Q3 cap" />
            <Policy ok label="Two signers present" />
            <Policy label="Vendor risk review · pending" />
          </Panel>

          <Panel title="Delegates" icon={<Users className="h-4 w-4 text-slate-500" />}>
            <Delegate name="Arjun Mehta" scope="Platform · up to ¥5M" />
            <Delegate name="Naomi Sato" scope="Legal · up to ¥2M" />
          </Panel>

          <Panel title="Recent decisions" icon={<Clock className="h-4 w-4 text-slate-500" />}>
            <Decision label="GitHub Enterprise renewal" tone="text-emerald-600" verdict="Approved" when="2d" />
            <Decision label="Contractor extension · Q3" tone="text-emerald-600" verdict="Approved" when="4d" />
            <Decision label="Off-site venue upgrade" tone="text-rose-600" verdict="Declined" when="1w" />
          </Panel>
        </aside>
      </div>
    </AppShell>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white/80 px-3 py-2 text-center shadow-sm">
      <div className={`font-serif text-xl ${tone}`}>{value}</div>
      <div className="text-[10px] uppercase tracking-wider text-slate-400">{label}</div>
    </div>
  );
}

function Tab({ children, active }: { children: React.ReactNode; active?: boolean }) {
  return (
    <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
      <span className="inline-flex items-center gap-1">{children}</span>
      {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
    </button>
  );
}

function Card({ priority, priorityTone, title, requester, summary, context }: {
  priority: string; priorityTone: string; title: string; requester: string; summary: string;
  context: { icon: React.ReactNode; label: string }[];
}) {
  return (
    <div className="px-5 py-5">
      <div className="flex items-center gap-2 text-[11px]">
        <span className={`rounded-md px-1.5 py-0.5 font-medium ${priorityTone}`}>{priority}</span>
        <span className="text-slate-400">Requested by {requester}</span>
      </div>
      <div className="mt-1 text-[15px] font-semibold text-slate-800">{title}</div>
      <p className="mt-1 text-sm text-slate-600">{summary}</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {context.map((c) => (
          <span key={c.label} className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600">
            {c.icon} {c.label}
          </span>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <button className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-emerald-700">
          <ThumbsUp className="h-3.5 w-3.5" /> Approve
        </button>
        <button className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50">
          <MessageSquare className="h-3.5 w-3.5 text-indigo-500" /> Ask for more
        </button>
        <button className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50">
          <ThumbsDown className="h-3.5 w-3.5 text-rose-500" /> Decline
        </button>
      </div>
    </div>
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

function Policy({ label, ok }: { label: string; ok?: boolean }) {
  return (
    <div className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm">
      <CheckSquare className={`h-3.5 w-3.5 ${ok ? "text-emerald-500" : "text-slate-300"}`} />
      <span className={ok ? "text-slate-700" : "text-slate-500"}>{label}</span>
    </div>
  );
}

function Delegate({ name, scope }: { name: string; scope: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5">
      <div className="text-sm text-slate-700">{name}</div>
      <div className="text-[11px] text-slate-400">{scope}</div>
    </div>
  );
}

function Decision({ label, verdict, tone, when }: { label: string; verdict: string; tone: string; when: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg px-2 py-1.5 text-sm">
      <span className="truncate text-slate-700">{label}</span>
      <span className="flex items-center gap-2 text-[11px]">
        <span className={`font-medium ${tone}`}>{verdict}</span>
        <span className="text-slate-400">{when}</span>
      </span>
    </div>
  );
}

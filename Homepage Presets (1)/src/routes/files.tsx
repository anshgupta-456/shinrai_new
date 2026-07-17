import { createFileRoute, Link } from "@tanstack/react-router";
import { AppShell, PageHeader } from "@/components/app-shell";
import {
  Search, Filter, Upload, FolderOpen, Sparkles, Quote,
  Star, ArrowUpRight, Clock, Users, ShieldCheck, Tag,
  FileText, FileSpreadsheet, FileType2,
} from "lucide-react";
import {
  SiGoogledrive, SiNotion, SiFigma,
} from "react-icons/si";

export const Route = createFileRoute("/files")({ component: FilesPage });

function FilesPage() {
  return (
    <AppShell>
      <PageHeader
        eyebrow="Files · 書類"
        title="Your company's living library"
        subtitle="Contracts, PDFs, meeting material, and business files — parsed, tagged, and turned into cited company knowledge."
        accent={
          <div className="mt-5 flex max-w-2xl flex-wrap items-center gap-2">
            <div className="flex flex-1 items-center gap-2 rounded-2xl border border-slate-200 bg-white/90 p-2 pl-4 shadow-sm">
              <Search className="h-4 w-4 text-slate-400" />
              <input
                className="flex-1 bg-transparent text-sm outline-none placeholder:text-slate-400"
                placeholder="Ask a file… e.g. 'MSA renewal clause with Datadog'"
              />
              <button className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white shadow-md hover:bg-indigo-700">
                <Sparkles className="h-4 w-4" />
              </button>
            </div>
            <button className="inline-flex items-center gap-1.5 rounded-2xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 shadow-sm hover:bg-slate-50">
              <Upload className="h-4 w-4" /> Upload
            </button>
          </div>
        }
        right={
          <div className="hidden shrink-0 flex-col items-end gap-1 text-right md:flex">
            <div className="text-[11px] uppercase tracking-[0.18em] text-slate-400">Indexed</div>
            <div className="font-serif text-3xl text-slate-900">4,218</div>
            <div className="text-xs text-slate-500">files · 12 sources · 2m ago</div>
          </div>
        }
      />

      <div className="grid grid-cols-12 gap-5">
        <main className="col-span-12 space-y-4 lg:col-span-8">
          <section className="rounded-2xl border border-slate-200/70 bg-white/85 shadow-sm backdrop-blur">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 pt-4">
              <nav className="flex gap-6 text-sm">
                <Tab active>All <Count n={4218} /></Tab>
                <Tab>Contracts <Count n={186} muted /></Tab>
                <Tab>Meeting notes <Count n={412} muted /></Tab>
                <Tab>Reports <Count n={94} muted /></Tab>
                <Tab>Shared with me <Count n={340} muted /></Tab>
              </nav>
              <button className="flex items-center gap-1 pb-3 text-sm text-slate-500">
                <Filter className="h-3.5 w-3.5" /> Filter
              </button>
            </div>
            <ul className="divide-y divide-slate-100">
              <Row
                icon={<FileType2 className="h-4 w-4 text-[#EC1C24]" />}
                kind="PDF · Contract"
                title="MSA — Datadog Japan K.K. (v4, executed)"
                snippet="Auto-renewal clause §12.3 triggers 60 days before Oct 14. Cited in 3 meetings this quarter."
                meta="12 pages · uploaded by Legal · 2d ago"
                tags={["auto-renew", "vendor", "signed"]}
                score={0.96}
              />
              <Row
                icon={<FileSpreadsheet className="h-4 w-4 text-[#217346]" />}
                kind="Spreadsheet"
                title="FY26 · Platform.xlsx"
                snippet="Q3 total operating: ¥42.8M. Referenced by 'Q3 Planning' Notion and last week's exec review."
                meta="Owner: Finance · viewed 1d ago"
                tags={["budget", "Q3", "finance"]}
                score={0.92}
              />
              <Row
                icon={<FileText className="h-4 w-4 text-[#2B579A]" />}
                kind="Word doc"
                title="Board pre-read — August cabinet session"
                snippet="Three-page brief covering platform, education, and factory KPIs. Marked confidential; access limited to 6 people."
                meta="Draft · edited by Arjun Mehta · 5h ago"
                tags={["board", "confidential"]}
                score={0.88}
              />
              <Row
                icon={<SiNotion className="h-4 w-4 text-slate-800" />}
                kind="Notion page"
                title="Q3 Platform Planning — v3"
                snippet="Final scope, hiring plan (12 FTE), and the observability migration decision recorded on Jul 2."
                meta="Updated 3d ago · by Arjun Mehta"
                tags={["planning", "platform"]}
                score={0.85}
              />
              <Row
                icon={<SiFigma className="h-4 w-4 text-[#F24E1E]" />}
                kind="Figma"
                title="Assistant · onboarding flow (v2)"
                snippet="Five screens covering first-run consent, source connection, and the first ask. Handoff ready."
                meta="Design · updated 6d ago"
                tags={["design", "handoff"]}
                score={0.79}
              />
              <Row
                icon={<SiGoogledrive className="h-4 w-4 text-[#0F9D58]" />}
                kind="Slides"
                title="All-hands — July edition"
                snippet="Slide 14 covers the Datadog vendor renewal timeline you asked about last week."
                meta="Owner: Comms · 9d ago"
                tags={["all-hands"]}
                score={0.74}
              />
            </ul>
          </section>

          <section className="rounded-2xl border border-slate-200/70 bg-white/85 p-5 shadow-sm backdrop-blur">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                <FolderOpen className="h-4 w-4 text-amber-500" /> Spaces
              </div>
              <button className="text-xs text-indigo-500">New space</button>
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Space name="Legal & contracts" count={186} tone="from-rose-50 to-white" dot="bg-rose-400" />
              <Space name="Board room" count={38} tone="from-indigo-50 to-white" dot="bg-indigo-400" />
              <Space name="Platform team" count={512} tone="from-sky-50 to-white" dot="bg-sky-400" />
              <Space name="Factory ops" count={274} tone="from-amber-50 to-white" dot="bg-amber-400" />
            </div>
          </section>
        </main>

        <aside className="col-span-12 space-y-4 lg:col-span-4">
          <div className="relative overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-50 via-white to-rose-50 p-5 shadow-sm">
            <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-indigo-500">
              <Sparkles className="h-3.5 w-3.5" /> Suggested reads
            </div>
            <p className="font-serif text-base leading-relaxed text-slate-800">
              You have <span className="rounded bg-amber-100/70 px-1">3 files</span> that touch this week's meetings. Skim them in ~6 minutes.
            </p>
            <button className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-indigo-600">
              Open reading list <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <Panel title="Pinned" icon={<Star className="h-4 w-4 text-amber-400" />}>
            <Pinned icon={<FileType2 className="h-4 w-4 text-[#EC1C24]" />} title="MSA — Datadog Japan" meta="Renews Oct 14" />
            <Pinned icon={<SiNotion className="h-4 w-4 text-slate-800" />} title="Q3 Platform Planning" meta="Living doc" />
            <Pinned icon={<FileSpreadsheet className="h-4 w-4 text-[#217346]" />} title="FY26 · Platform" meta="Budget source of truth" />
          </Panel>

          <Panel title="Recent activity" icon={<Clock className="h-4 w-4 text-slate-500" />}>
            <Activity who="Arjun" what="edited Board pre-read" when="5h" />
            <Activity who="Legal" what="uploaded MSA v4" when="2d" />
            <Activity who="Finance" what="revised FY26 Platform" when="3d" />
          </Panel>

          <Panel title="Access & safety" icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />}>
            <Safety label="Confidential" value="12 files · access-gated" />
            <Safety label="PII detected" value="4 files flagged for review" />
            <Safety label="Sharing" value="No external links this week" />
          </Panel>

          <Link to="/brain" className="block rounded-2xl border border-slate-200 bg-white/85 p-4 text-sm text-slate-600 shadow-sm hover:border-indigo-200">
            <div className="flex items-center gap-2 text-slate-800">
              <Quote className="h-4 w-4 text-indigo-400" />
              <span className="font-serif italic">"A well-kept file is a decision made twice."</span>
            </div>
            <div className="mt-1 text-xs text-slate-400">Ask the Brain to cite these files →</div>
          </Link>
        </aside>
      </div>
    </AppShell>
  );
}

function Row({ icon, kind, title, snippet, meta, tags, score }: { icon: React.ReactNode; kind: string; title: string; snippet: string; meta: string; tags: string[]; score: number }) {
  return (
    <li className="group flex gap-3 px-5 py-4 transition hover:bg-slate-50/60">
      <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-50 ring-1 ring-slate-100">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          <span className="font-medium uppercase tracking-wider">{kind}</span>
          <span>·</span>
          <span>{meta}</span>
        </div>
        <div className="mt-0.5 text-sm font-semibold text-slate-800">{title}</div>
        <p className="mt-1 text-sm text-slate-600">{snippet}</p>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {tags.map((t) => (
            <span key={t} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-600">
              <Tag className="h-2.5 w-2.5" /> {t}
            </span>
          ))}
        </div>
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

function Tab({ children, active }: { children: React.ReactNode; active?: boolean }) {
  return (
    <button className={`relative pb-3 text-sm ${active ? "font-semibold text-indigo-600" : "text-slate-500"}`}>
      <span className="inline-flex items-center gap-1">{children}</span>
      {active && <span className="absolute -bottom-px left-0 right-0 h-0.5 rounded bg-indigo-500" />}
    </button>
  );
}

function Count({ n, muted }: { n: number; muted?: boolean }) {
  return (
    <span className={`ml-1 rounded-full px-1.5 text-[10px] ${muted ? "text-slate-400" : "bg-indigo-50 text-indigo-600"}`}>
      {n.toLocaleString()}
    </span>
  );
}

function Space({ name, count, tone, dot }: { name: string; count: number; tone: string; dot: string }) {
  return (
    <div className={`rounded-xl border border-slate-200/70 bg-gradient-to-br ${tone} p-3`}>
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${dot}`} />
        <div className="text-sm font-medium text-slate-800">{name}</div>
      </div>
      <div className="mt-1 text-[11px] text-slate-500">{count} files</div>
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

function Pinned({ icon, title, meta }: { icon: React.ReactNode; title: string; meta: string }) {
  return (
    <div className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-slate-50">
      <span className="grid h-7 w-7 place-items-center rounded-md bg-slate-50 ring-1 ring-slate-100">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-slate-800">{title}</div>
        <div className="text-[11px] text-slate-400">{meta}</div>
      </div>
    </div>
  );
}

function Activity({ who, what, when }: { who: string; what: string; when: string }) {
  return (
    <div className="flex items-start gap-2 text-sm text-slate-600">
      <Users className="mt-0.5 h-3.5 w-3.5 text-slate-400" />
      <div className="flex-1"><span className="font-medium text-slate-800">{who}</span> {what}</div>
      <span className="text-[11px] text-slate-400">{when}</span>
    </div>
  );
}

function Safety({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between rounded-lg bg-emerald-50/40 px-2 py-1.5">
      <span className="text-xs font-medium text-emerald-700">{label}</span>
      <span className="text-[11px] text-slate-500">{value}</span>
    </div>
  );
}

import { SidebarProvider } from "@/components/ui/sidebar";
import { AppSidebar } from "@/components/app-sidebar";
import { Search, Bell, ChevronDown, Sun } from "lucide-react";
import bgJapan from "@/assets/bg-japan.jpg";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <SidebarProvider style={{ "--sidebar-width": "16rem" } as React.CSSProperties}>
      <AppSidebar />
      <div className="relative min-h-screen w-full overflow-hidden bg-[#f6f8fc] text-slate-800">
        <div
          className="pointer-events-none absolute inset-0 bg-cover bg-center bg-no-repeat opacity-[0.14]"
          style={{ backgroundImage: `url(${bgJapan})` }}
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-white/70 via-white/60 to-white" />
        <div className="pointer-events-none absolute -top-40 -left-32 h-96 w-96 rounded-full bg-sky-200/40 blur-3xl" />
        <div className="pointer-events-none absolute top-1/3 -right-40 h-96 w-96 rounded-full bg-rose-200/30 blur-3xl" />
        <div className="pointer-events-none absolute bottom-0 left-1/3 h-80 w-80 rounded-full bg-amber-100/40 blur-3xl" />

        <div className="relative mx-auto max-w-7xl px-6 py-5">
          <header className="mb-6 flex items-center justify-between gap-6">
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
          {children}
        </div>
      </div>
    </SidebarProvider>
  );
}

export function PageHeader({
  eyebrow, title, subtitle, accent, right,
}: { eyebrow?: string; title: string; subtitle?: string; accent?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="relative mb-5 overflow-hidden rounded-3xl border border-slate-200/70 bg-white/80 p-6 shadow-[0_20px_60px_-30px_rgba(30,41,90,0.35)] backdrop-blur">
      <div className="pointer-events-none absolute inset-0 bg-no-repeat opacity-60"
        style={{ backgroundImage: `url(${bgJapan})`, backgroundSize: "100% 100%" }} />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-white via-white/60 to-white/10" />
      <div className="relative flex items-start justify-between gap-6">
        <div className="min-w-0">
          {eyebrow && (
            <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">{eyebrow}</div>
          )}
          <h1 className="font-serif text-3xl leading-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1.5 max-w-xl text-sm text-slate-500">{subtitle}</p>}
          {accent}
        </div>
        {right}
      </div>
    </section>
  );
}
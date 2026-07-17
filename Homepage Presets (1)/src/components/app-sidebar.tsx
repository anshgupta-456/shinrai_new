import {
  Home, Bot, Mail, Calendar, Video, FileText, Brain, CheckSquare,
  Settings, ChevronDown,
} from "lucide-react";
import {
  Sidebar, SidebarContent, SidebarGroup, SidebarGroupContent, SidebarGroupLabel,
  SidebarHeader, SidebarFooter, SidebarMenu, SidebarMenuButton, SidebarMenuItem,
} from "@/components/ui/sidebar";
import { Link, useRouterState } from "@tanstack/react-router";
import logo from "@/assets/shinrai-logo.png";

const corporate = [
  { title: "Home", icon: Home, to: "/" },
  { title: "Assistant", icon: Bot, to: "/assistant" },
  { title: "Email", icon: Mail, to: "/email" },
  { title: "Calendar", icon: Calendar, to: "/calendar" },
  { title: "Meetings", icon: Video, to: "/meetings" },
  { title: "Files", icon: FileText, to: "/files" },
  { title: "Brain", icon: Brain, to: "/brain" },
  { title: "Approvals", icon: CheckSquare, to: "/approvals" },
];

export function AppSidebar() {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  return (
    <Sidebar className="border-r-0 bg-[#0f1633] text-slate-200 [&_[data-sidebar=sidebar]]:bg-[#0f1633]">
      <SidebarHeader className="px-4 py-5">
        <div className="flex items-center gap-2.5">
          <div className="grid h-9 w-9 place-items-center overflow-hidden rounded-lg bg-black/40 ring-1 ring-orange-500/20">
            <img src={logo} alt="Shinrai" className="h-9 w-9 object-cover" />
          </div>
          <div className="flex flex-col leading-tight">
            <span className="text-sm font-semibold tracking-[0.22em] text-white">SHINRAI</span>
            <span className="text-[10px] tracking-[0.15em] text-slate-500">信 · trust</span>
          </div>
        </div>
      </SidebarHeader>

      <SidebarContent className="px-2">
        <SidebarGroup>
          <SidebarGroupLabel className="text-[10px] font-semibold tracking-[0.18em] text-slate-500">
            CORPORATE
          </SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {corporate.map((item) => (
                <SidebarMenuItem key={item.title}>
                  <SidebarMenuButton
                    asChild
                    className="h-10 rounded-lg text-slate-300 hover:bg-white/5 hover:text-white data-[active=true]:bg-indigo-600 data-[active=true]:text-white data-[active=true]:font-semibold data-[active=true]:shadow-[0_6px_20px_-6px_rgba(99,102,241,0.6)]"
                    isActive={pathname === item.to}
                  >
                    <Link to={item.to as any}>
                      <item.icon className="h-4 w-4" />
                      <span className="text-sm">{item.title}</span>
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup className="mt-auto">
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton className="h-9 rounded-lg text-slate-300 hover:bg-white/5 hover:text-white">
                  <Settings className="h-4 w-4" />
                  <span className="text-sm">Settings</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="p-3">
        <div className="flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 p-2">
          <div className="grid h-8 w-8 place-items-center rounded-full bg-white text-xs font-semibold text-indigo-900">
            HY
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium text-white">Hiroshi Yamamoto</div>
            <div className="flex items-center gap-1 text-[11px] text-slate-400">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Cabinet Secretariat
            </div>
          </div>
          <ChevronDown className="h-4 w-4 text-slate-400" />
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}

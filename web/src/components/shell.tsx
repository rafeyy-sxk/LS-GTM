"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import {
  Activity,
  Briefcase,
  Inbox,
  LayoutDashboard,
  Moon,
  Phone,
  Radar,
  Radio,
  SlidersHorizontal,
  Search,
  Send,
  Settings,
  Sun,
  Users,
} from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, type Summary } from "@/lib/api";
import { celebrate } from "@/lib/celebrate";
import { CommandPalette } from "@/components/command-palette";
import { Header } from "@/components/layout/header";
import { Main } from "@/components/layout/main";
import { Button } from "@/components/ui/button";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
} from "@/components/ui/sidebar";

const GROUPS = [
  { label: "Hunt", items: [
    { href: "/demand", label: "Demand Radar", icon: Radar },
    { href: "/signals", label: "Signals", icon: Radio },
    { href: "/communities", label: "Communities", icon: Activity },
    { href: "/filters", label: "Filters", icon: SlidersHorizontal },
  ]},
  { label: "Leads", items: [
    { href: "/qualified", label: "Qualified", icon: Users },
    { href: "/dossiers", label: "Dossiers", icon: Briefcase },
    { href: "/pipeline", label: "Pipeline", icon: LayoutDashboard },
  ]},
  { label: "Outreach", items: [
    { href: "/motions", label: "Motions", icon: Send },
    { href: "/outreach", label: "Drafts", icon: Send },
    { href: "/linkedin", label: "LinkedIn", icon: Users },
    { href: "/calls", label: "Calls", icon: Phone },
    { href: "/replies", label: "Replies", icon: Inbox },
  ]},
  { label: "Settings", items: [{ href: "/settings", label: "Settings", icon: Settings }] },
];

type HuntStatus = {
  last_hunt_at?: string | null;
  next_hunt_label?: string;
  run?: { status?: string } | null;
};

function relativeTime(value?: string | null) {
  if (!value) return "never";
  const delta = Date.now() - new Date(value).getTime();
  const minutes = Math.max(0, Math.round(delta / 60000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return `${hours}h ago`;
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, setTheme } = useTheme();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [hunt, setHunt] = useState<HuntStatus | null>(null);
  const [presets, setPresets] = useState<{ preset_id: string; name: string; filters: Record<string, unknown> }[]>([]);
  const [presetId, setPresetId] = useState("all");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    api<Summary>("/api/summary").then(setSummary).catch(() => setSummary(null));
    api<HuntStatus & { settings?: { preset_id?: string } }>("/api/hunt").then((payload) => {
      setHunt(payload);
      if (payload.settings?.preset_id) setPresetId(payload.settings.preset_id);
    }).catch(() => setHunt(null));
    api<{ preset_id: string; name: string; filters: Record<string, unknown> }[]>("/api/presets").then(setPresets).catch(() => setPresets([]));
  }, [pathname]);

  async function huntNow() {
    setRunning(true);
    try {
      await api("/api/hunt/start", { method: "POST", body: JSON.stringify({ live: true }) });
      let status = await api<HuntStatus>("/api/hunt");
      while (status.run?.status === "running") {
        status = await api<HuntStatus>("/api/hunt/step", { method: "POST", body: "{}" });
        setHunt(status);
      }
      celebrate();
      toast.success("Hunt finished");
      router.push("/qualified");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Hunt failed");
    } finally {
      setRunning(false);
    }
  }

  const crumbs = pathname.split("/").filter(Boolean);

  return (
    <SidebarProvider>
      <a href="#main-content" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 rounded-md bg-background px-3 py-2">Skip to content</a>
      <Sidebar collapsible="icon" variant="inset">
        <SidebarHeader>
          <Link href="/overview" className="flex items-center gap-3 px-2 py-1">
            <img src="/brand/lsgtm-icon-192.png" alt="" width={36} height={36} className="h-9 w-9 shrink-0 rounded-xl" />
            <div className="group-data-[collapsible=icon]:hidden">
              <div className="font-display text-lg">LS GTM</div>
              <div className="text-xs text-muted-foreground">Find clients who need you</div>
            </div>
          </Link>
        </SidebarHeader>
        <SidebarContent>
          {GROUPS.map((group) => (
            <SidebarGroup key={group.label}>
              <SidebarGroupLabel>{group.label}</SidebarGroupLabel>
              <SidebarMenu>
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                  return (
                    <SidebarMenuItem key={item.href}>
                      <SidebarMenuButton isActive={active} tooltip={item.label} render={<Link href={item.href} />}>
                        <Icon />
                        <span>{item.label}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  );
                })}
              </SidebarMenu>
            </SidebarGroup>
          ))}
        </SidebarContent>
        <SidebarFooter>
          <div className="px-2 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
            {summary?.ai?.label || "AI: off, using rules & templates"}
          </div>
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      <SidebarInset>
        <Header>
          <div className="hidden text-xs text-muted-foreground md:block">
            {crumbs.map((crumb, index) => <span key={`${crumb}-${index}`}>{index > 0 ? " / " : ""}{crumb}</span>)}
          </div>
          <button
            type="button"
            className="ml-auto hidden min-w-48 items-center gap-2 rounded-xl border border-border bg-card px-3 py-2 text-left text-sm text-muted-foreground md:flex"
            onClick={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }))}
          >
            <Search size={14} /> Search <kbd className="ml-auto text-[10px]">⌘K</kbd>
          </button>
          <select
            aria-label="Preset"
            className="hidden rounded-xl border border-border bg-card px-2 py-2 text-xs lg:block"
            value={presetId}
            onChange={async (event) => {
              const next = event.target.value;
              setPresetId(next);
              const preset = presets.find((item) => item.preset_id === next);
              await api("/api/onboarding", {
                method: "POST",
                body: JSON.stringify({
                  preset_id: next === "all" ? "" : next,
                  geography: String(preset?.filters.geography || "any"),
                  work_modes: preset?.filters.work_mode && preset.filters.work_mode !== "any" ? [preset.filters.work_mode] : ["remote", "hybrid", "onsite"],
                }),
              });
              toast.success(next === "all" ? "Using all services" : `Preset ${preset?.name || next} saved`);
            }}
          >
            <option value="all">All services</option>
            {presets.map((preset) => <option key={preset.preset_id} value={preset.preset_id}>{preset.name}</option>)}
          </select>
          <span className="hidden rounded-full bg-violet-100 px-3 py-1 text-xs font-medium text-violet-800 lg:inline dark:bg-violet-950 dark:text-violet-100">
            Last hunt: {relativeTime(hunt?.last_hunt_at)} · Next: {hunt?.next_hunt_label || "06:00 UTC"}
          </span>
          <Button className="shimmer-btn" onClick={huntNow} disabled={running}>
            {running ? "Hunting…" : "Hunt now"}
          </Button>
          <Button variant="outline" size="icon" aria-label="Toggle dark mode" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
          </Button>
          <Link href="/login" className="rounded-xl border border-border px-3 py-2 text-sm">Account</Link>
        </Header>
        <Main>{children}</Main>
        <CommandPalette />
      </SidebarInset>
    </SidebarProvider>
  );
}

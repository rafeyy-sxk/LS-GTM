"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import {
  Activity,
  Inbox,
  LayoutDashboard,
  Moon,
  Radio,
  Send,
  Settings,
  Sun,
  Users,
} from "lucide-react";
import { useEffect, useState } from "react";
import { api, type Summary } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CommandPalette } from "@/components/command-palette";

const NAV = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/signals", label: "Signals", icon: Radio },
  { href: "/leads", label: "Leads", icon: Users },
  { href: "/pipeline", label: "Pipeline", icon: Users },
  { href: "/outreach", label: "Outreach queue", icon: Send },
  { href: "/calls", label: "Call list", icon: Send },
  { href: "/linkedin", label: "LinkedIn tasks", icon: Users },
  { href: "/replies", label: "Replies", icon: Inbox },
  { href: "/channels", label: "Channels", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const [summary, setSummary] = useState<Summary | null>(null);

  useEffect(() => {
    api<Summary>("/api/summary").then(setSummary).catch(() => setSummary(null));
  }, [pathname]);

  const badge =
    summary?.status_badge ||
    (summary?.controls?.outreach_mode === "PAUSED"
      ? "Paused"
      : summary?.controls?.outreach_mode === "AUTO_SEND"
        ? `Auto-send · ${summary.controls.sends_per_inbox_min}–${summary.controls.sends_per_inbox_max}/inbox/day`
        : "Draft only · human approval required");

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="bg-[var(--sidebar)] text-[var(--sidebar-text)] lg:min-h-screen">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-500 text-sm font-bold text-slate-950">LG</div>
          <div>
            <div className="text-sm font-semibold text-white">LS-GTM</div>
            <div className="text-xs text-slate-400">Client acquisition</div>
          </div>
        </div>
        <nav className="grid gap-1 px-3 pb-4" aria-label="Primary">
          {NAV.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition",
                  active ? "bg-white/10 text-white" : "hover:bg-white/5",
                )}
              >
                <Icon size={16} />
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div>
        <header className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--background)]/90 px-5 py-3 backdrop-blur">
          <input
            aria-label="Search"
            placeholder="Search leads, companies, signals"
            className="w-full max-w-md rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-sm"
          />
          <div className="flex items-center gap-3">
            <span className="hidden rounded-full bg-[var(--accent-soft)] px-3 py-1 text-xs font-medium text-teal-900 dark:text-teal-100 sm:inline">
              {badge}
            </span>
            <span className="hidden rounded-full border border-[var(--border)] px-3 py-1 text-xs text-[var(--muted)] md:inline" title={summary?.ai?.note || "AI status"}>
              {summary?.ai?.label || "AI: off, using rules & templates"}
            </span>
            <button
              type="button"
              aria-label="Toggle dark mode"
              className="rounded-lg border border-[var(--border)] p-2"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            <Link href="/login" className="rounded-lg border border-[var(--border)] px-3 py-2 text-sm">
              Account
            </Link>
          </div>
        </header>
        <main className="p-5">{children}</main>
        <CommandPalette />
      </div>
    </div>
  );
}

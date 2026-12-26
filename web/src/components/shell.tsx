"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { ChevronDown, Moon, MoreHorizontal, Search, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { runHuntNow } from "@/lib/run-hunt";
import { signOutSession } from "@/lib/session";
import { CommandPalette } from "@/components/command-palette";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const TABS = [
  { href: "/overview", label: "Overview", match: ["/overview"] },
  { href: "/qualified", label: "Leads", match: ["/qualified", "/dossiers", "/pipeline", "/leads", "/dossier"] },
  { href: "/signals", label: "Hunt", match: ["/signals", "/filters", "/sources"] },
  { href: "/demand", label: "Demand Radar", match: ["/demand"] },
  { href: "/communities", label: "Communities", match: ["/communities"] },
  { href: "/outreach", label: "Outreach", match: ["/outreach", "/motions", "/linkedin", "/calls", "/replies", "/channels"] },
  { href: "/settings", label: "Settings", match: ["/settings"] },
];

const MORE = [
  { href: "/signals", label: "Signals" },
  { href: "/filters", label: "Filters" },
  { href: "/dossiers", label: "Dossiers" },
  { href: "/pipeline", label: "Pipeline" },
  { href: "/leads", label: "Lead table" },
  { href: "/motions", label: "Motions" },
  { href: "/linkedin", label: "LinkedIn" },
  { href: "/calls", label: "Calls" },
  { href: "/replies", label: "Replies" },
  { href: "/channels", label: "Channels" },
];

const DOCK = TABS.filter((tab) => ["/overview", "/qualified", "/signals", "/demand", "/outreach"].includes(tab.href));

function isActive(pathname: string, match: string[]) {
  return match.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, setTheme } = useTheme();
  const [running, setRunning] = useState(false);

  useEffect(() => {
    api("/api/onboarding").catch(() => null);
  }, [pathname]);

  async function huntNow() {
    setRunning(true);
    try {
      await runHuntNow();
      toast.success("Hunt finished");
      router.push("/qualified");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Hunt failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 rounded-md bg-background px-3 py-2">Skip to content</a>
      <header className="sticky top-0 z-40 border-b border-zinc-200 bg-white/95 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4 md:px-6">
          <Link href="/overview" className="flex shrink-0 items-center gap-2">
            <img src="/brand/lsgtm-icon-192.png" alt="" width={32} height={32} className="h-8 w-8 rounded-[10px] object-cover" />
            <span className="brand-name text-sm">LS GTM</span>
          </Link>
          <nav className="hidden min-w-0 flex-1 items-center gap-4 lg:flex">
            {TABS.map((tab) => {
              const active = isActive(pathname, tab.match);
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`relative py-1 text-sm ${active ? "text-foreground" : "text-zinc-500 hover:text-foreground"}`}
                >
                  {tab.label}
                  {active && <span className="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-[#7C5CFF]" />}
                </Link>
              );
            })}
            <DropdownMenu>
              <DropdownMenuTrigger className="flex items-center gap-1 py-2 text-sm text-zinc-500 hover:text-foreground">
                More <ChevronDown size={14} />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="min-w-40">
                {MORE.map((item) => (
                  <DropdownMenuItem key={item.href} onClick={() => router.push(item.href)}>{item.label}</DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              className="hidden items-center gap-2 rounded-lg border border-zinc-200 px-3 py-1.5 text-xs text-zinc-500 md:flex dark:border-zinc-800"
              onClick={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }))}
            >
              <Search size={14} /> Search <kbd className="text-[10px]">⌘K</kbd>
            </button>
            <Button className="h-9 rounded-lg bg-[#7C5CFF] px-3 text-xs text-white hover:bg-[#6b4ef0]" onClick={huntNow} disabled={running}>
              {running ? "Hunting…" : "Run hunt now"}
            </Button>
            <Button variant="outline" size="icon" aria-label="Toggle dark mode" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger aria-label="Account menu" className="rounded-full">
                <Avatar>
                  <AvatarFallback className="bg-zinc-100 text-xs font-semibold text-[#0B1026] dark:bg-zinc-800 dark:text-white">AR</AvatarFallback>
                </Avatar>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => router.push("/settings")}>Settings</DropdownMenuItem>
                <DropdownMenuItem
                  onClick={async () => {
                    await signOutSession();
                    window.location.href = "/login";
                  }}
                >
                  Sign out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </header>
      <main id="main-content" className="mx-auto w-full max-w-6xl px-4 py-10 pb-[calc(6.5rem+env(safe-area-inset-bottom))] md:px-6 lg:pb-12">
        {children}
      </main>
      <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-zinc-200 bg-white pb-[env(safe-area-inset-bottom)] lg:hidden dark:border-zinc-800 dark:bg-zinc-950">
        <div className="mx-auto flex max-w-6xl items-center justify-around px-2 py-2">
          {DOCK.map((tab) => {
            const active = isActive(pathname, tab.match);
            return (
              <Link key={tab.href} href={tab.href} className={`px-2 py-2 text-xs ${active ? "font-semibold text-[#7C5CFF]" : "text-zinc-500"}`}>
                {tab.label}
              </Link>
            );
          })}
          <DropdownMenu>
            <DropdownMenuTrigger aria-label="More pages" className="px-2 py-2 text-zinc-500">
              <MoreHorizontal size={18} />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" side="top">
              {MORE.concat([{ href: "/communities", label: "Communities" }, { href: "/settings", label: "Settings" }]).map((item) => (
                <DropdownMenuItem key={item.href} onClick={() => router.push(item.href)}>{item.label}</DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </nav>
      <CommandPalette />
    </div>
  );
}

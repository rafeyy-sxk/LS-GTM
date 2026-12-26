"use client";

import { cn } from "@/lib/utils";
import { Separator } from "@/components/ui/separator";
import { SidebarTrigger } from "@/components/ui/sidebar";

export function Header({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <header className={cn("sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl", className)}>
      <div className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-pink-500 via-orange-400 via-violet-500 to-cyan-400" />
        <div className="flex h-16 items-center gap-3 px-4">
          <SidebarTrigger variant="outline" className="max-md:scale-110" />
          <Separator orientation="vertical" className="h-6" />
          {children}
        </div>
      </div>
    </header>
  );
}

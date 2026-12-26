import { cn } from "@/lib/utils";

export function cnButton(variant: "primary" | "quiet" | "danger" = "primary") {
  return cn(
    "inline-flex items-center justify-center rounded-lg px-3 py-2 text-sm font-medium transition",
    variant === "primary" && "bg-teal-700 text-white hover:bg-teal-800 dark:bg-teal-500 dark:text-slate-950",
    variant === "quiet" && "border border-[var(--border)] bg-[var(--card)] hover:bg-black/5 dark:hover:bg-white/5",
    variant === "danger" && "bg-red-700 text-white hover:bg-red-800",
  );
}

export function Card({ className, children }: { className?: string; children: React.ReactNode }) {
  return <section className={cn("rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 shadow-sm", className)}>{children}</section>;
}

export function Pill({ children, tone = "slate" }: { children: React.ReactNode; tone?: "slate" | "green" | "amber" | "red" }) {
  const tones = {
    slate: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200",
    green: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
    amber: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
    red: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
  };
  return <span className={cn("inline-flex rounded-full px-2 py-0.5 text-xs font-medium", tones[tone])}>{children}</span>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-slate-200/80 dark:bg-slate-800", className)} />;
}

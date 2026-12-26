import { cn } from "@/lib/utils";

export function cnButton(variant: "primary" | "quiet" | "danger" = "primary") {
  return cn(
    "inline-flex items-center justify-center rounded-xl px-3 py-2 text-sm font-medium transition",
    variant === "primary" && "shimmer-btn shadow-lg shadow-fuchsia-500/20",
    variant === "quiet" && "border border-border bg-card hover:bg-muted",
    variant === "danger" && "bg-rose-600 text-white hover:bg-rose-700",
  );
}

export function Card({ className, children }: { className?: string; children: React.ReactNode }) {
  return <section className={cn("hover-lift rounded-2xl border border-border bg-card p-5 shadow-sm", className)}>{children}</section>;
}

export function Pill({ children, tone = "slate" }: { children: React.ReactNode; tone?: "slate" | "green" | "amber" | "red" }) {
  const tones = {
    slate: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-100",
    green: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-100",
    amber: "bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-100",
    red: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-100",
  };
  return <span className={cn("inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold", tones[tone])}>{children}</span>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-muted", className)} />;
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="page-title">{title}</h1>
        {description && <p className="mt-2 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions}
    </div>
  );
}

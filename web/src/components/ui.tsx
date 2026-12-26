import { Icon3D } from "@/components/brand-assets";
import { cn } from "@/lib/utils";

export function cnButton(variant: "primary" | "quiet" | "danger" = "primary") {
  return cn(
    "inline-flex items-center justify-center rounded-xl px-3 py-2 text-sm font-medium transition",
    variant === "primary" && "bg-[#7C5CFF] text-white hover:bg-[#6b4ef0]",
    variant === "quiet" && "border border-border bg-card hover:bg-muted",
    variant === "danger" && "bg-rose-600 text-white hover:bg-rose-700",
  );
}

export function Card({ className, children }: { className?: string; children: React.ReactNode }) {
  return <section className={cn("rounded-xl border border-zinc-200 bg-card p-5 shadow-sm dark:border-zinc-800", className)}>{children}</section>;
}

export function Pill({ children, tone = "slate" }: { children: React.ReactNode; tone?: "slate" | "green" | "amber" | "red" }) {
  const tones = {
    slate: "text-zinc-500",
    green: "text-zinc-700 dark:text-zinc-200",
    amber: "text-zinc-700 dark:text-zinc-200",
    red: "text-rose-600",
  };
  return <span className={cn("inline-flex text-xs font-medium tabular-nums", tones[tone])}>{children}</span>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-muted", className)} />;
}

export function PageHeader({ title, description, actions, icon }: { title: string; description?: string; actions?: React.ReactNode; icon?: string }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="flex items-start gap-3">
        {icon && <Icon3D name={icon} size={56} className="mt-0.5 shrink-0" />}
        <div>
          <h1 className="page-title">{title}</h1>
          {description && <p className="mt-2 max-w-2xl text-sm text-muted-foreground">{description}</p>}
        </div>
      </div>
      {actions}
    </div>
  );
}

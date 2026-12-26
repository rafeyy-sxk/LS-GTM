import { cn } from "@/lib/utils";

export function Main({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <main id="main-content" className={cn("mx-auto w-full max-w-7xl px-4 py-6", className)}>
      {children}
    </main>
  );
}

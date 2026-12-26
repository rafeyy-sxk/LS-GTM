"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Area, AreaChart, ResponsiveContainer, Tooltip } from "recharts";
import { toast } from "sonner";
import { Icon3D } from "@/components/brand-assets";
import { Card, Skeleton } from "@/components/ui";
import { Button } from "@/components/ui/button";
import { HuntWizard } from "@/components/hunt-wizard";
import { api } from "@/lib/api";
import { runHuntNow } from "@/lib/run-hunt";

type Analytics = {
  kpis: Record<string, number>;
  funnel: { label: string; value: number }[];
  sparklines: { signals: number[]; sends: number[] };
};
type Qualified = { id: number; company_name: string; company_domain?: string; score: number; service_interest: string };
type HuntStatus = { settings: { onboarded: boolean }; qualified: Qualified[] };

export default function OverviewPage() {
  const router = useRouter();
  const [data, setData] = useState<Analytics | null>(null);
  const [qualified, setQualified] = useState<Qualified[]>([]);
  const [hunt, setHunt] = useState<HuntStatus | null>(null);
  const [hunting, setHunting] = useState(false);

  useEffect(() => {
    Promise.all([
      api<Analytics>("/api/analytics").then(setData).catch(() => setData(null)),
      api<Qualified[]>("/api/qualified").then(setQualified).catch(() => setQualified([])),
      api<HuntStatus>("/api/hunt").then(setHunt).catch(() => setHunt(null)),
      api("/api/onboarding").catch(() => null),
    ]);
  }, []);

  async function huntNow() {
    setHunting(true);
    try {
      await runHuntNow();
      toast.success("Hunt finished");
      router.push("/qualified");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Hunt failed");
    } finally {
      setHunting(false);
    }
  }

  const header = (
    <div className="flex items-start justify-between gap-4">
      <div>
        <h1 className="page-title">Overview</h1>
        <p className="mt-2 text-sm text-zinc-500">Good to see you. {qualified.length} qualified leads ready.</p>
      </div>
      <Icon3D name="rocket" size={40} />
    </div>
  );

  const showWizard = !hunt?.settings.onboarded || qualified.length === 0;
  const signalSeries = data?.sparklines.signals || [];
  const chartEmpty = !data || signalSeries.length === 0 || signalSeries.every((point) => !point);

  if (!data) {
    return (
      <div className="grid gap-8">
        {header}
        {showWizard && <HuntWizard />}
        <div className="grid gap-4 md:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-28" />)}
        </div>
      </div>
    );
  }

  const kpis = [
    ["Qualified leads", qualified.length],
    ["Signals", data.kpis.signals || 0],
    ["Drafts", data.kpis.pending_drafts || 0],
    ["Replies", data.kpis.replies || 0],
  ] as const;

  return (
    <div className="grid gap-8">
      {header}

      {showWizard && <HuntWizard />}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map(([label, value]) => (
          <Card key={label}>
            <div className="text-xs text-zinc-500">{label}</div>
            <div className="mt-2 text-3xl font-medium tabular-nums">{value}</div>
          </Card>
        ))}
      </div>

      <Card>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-medium">Signal volume</h2>
          <Link href="/signals" className="text-sm text-[#7C5CFF]">View all</Link>
        </div>
        {chartEmpty ? (
          <div className="flex h-56 flex-col items-center justify-center gap-3 text-center">
            <Icon3D name="radar" size={40} />
            <p className="text-sm text-zinc-500">No signals yet. Run a hunt to start.</p>
            <Button className="h-9 rounded-lg bg-[#7C5CFF] px-3 text-xs text-white hover:bg-[#6b4ef0]" onClick={huntNow} disabled={hunting}>
              {hunting ? "Hunting…" : "Run hunt now"}
            </Button>
          </div>
        ) : (
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={signalSeries.map((point, index) => ({ index, point }))}>
                <Tooltip />
                <Area dataKey="point" stroke="#7C5CFF" fill="#7C5CFF" fillOpacity={0.08} strokeWidth={1.5} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <Card>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-medium">Top leads</h2>
          <Link href="/qualified" className="text-sm text-[#7C5CFF]">View all</Link>
        </div>
        <div className="divide-y divide-zinc-200 dark:divide-zinc-800">
          {qualified.length === 0 && <p className="py-3 text-sm text-zinc-500">No qualified leads yet.</p>}
          {qualified.slice(0, 5).map((lead) => (
            <Link key={lead.id} href={`/dossier/${lead.id}`} className="flex items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <div className="truncate text-sm font-medium">{lead.company_name}</div>
                <div className="truncate text-xs text-zinc-500">{lead.service_interest}</div>
              </div>
              <div className="text-sm tabular-nums text-zinc-500">{lead.score}</div>
            </Link>
          ))}
        </div>
      </Card>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Area, AreaChart, ResponsiveContainer, Tooltip } from "recharts";
import { Icon3D } from "@/components/brand-assets";
import { Card, Skeleton } from "@/components/ui";
import { HuntWizard } from "@/components/hunt-wizard";
import { api } from "@/lib/api";

type Analytics = {
  kpis: Record<string, number>;
  funnel: { label: string; value: number }[];
  sparklines: { signals: number[]; sends: number[] };
};
type Qualified = { id: number; company_name: string; company_domain?: string; score: number; service_interest: string };
type HuntStatus = { settings: { onboarded: boolean }; qualified: Qualified[] };

export default function OverviewPage() {
  const [data, setData] = useState<Analytics | null>(null);
  const [qualified, setQualified] = useState<Qualified[]>([]);
  const [hunt, setHunt] = useState<HuntStatus | null>(null);

  useEffect(() => {
    api<Analytics>("/api/analytics").then(setData).catch(() => setData(null));
    api<Qualified[]>("/api/qualified").then(setQualified).catch(() => setQualified([]));
    api<HuntStatus>("/api/hunt").then(setHunt).catch(() => setHunt(null));
  }, []);

  if (!data) {
    return (
      <div className="grid gap-4 md:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-28" />)}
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
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-xs text-zinc-500">Overview</p>
          <h1 className="mt-1 text-3xl font-medium tracking-tight md:text-4xl">Good to see you.</h1>
          <p className="mt-2 text-sm text-zinc-500">{qualified.length} qualified leads ready.</p>
        </div>
        <Icon3D name="rocket" size={40} />
      </div>

      {(!hunt?.settings.onboarded || qualified.length === 0) && <HuntWizard />}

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
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={(data.sparklines.signals || []).map((point, index) => ({ index, point }))}>
              <Tooltip />
              <Area dataKey="point" stroke="#7C5CFF" fill="#7C5CFF" fillOpacity={0.08} strokeWidth={1.5} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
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

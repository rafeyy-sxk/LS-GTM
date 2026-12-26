"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { motion } from "framer-motion";
import { Card, PageHeader, Pill, Skeleton } from "@/components/ui";
import { CountUp } from "@/components/count-up";
import { HuntWizard } from "@/components/hunt-wizard";
import { LazyScene } from "@/components/lazy-scene";
import { MeshGradient } from "@/components/mesh-gradient";
import { api } from "@/lib/api";

type Analytics = {
  kpis: Record<string, number>;
  funnel: { label: string; value: number }[];
  activity: { contact_name: string; activity_type: string; note: string }[];
  sparklines: { signals: number[]; sends: number[] };
};
type Qualified = { id: number; company_name: string; company_domain?: string; score: number; service_interest: string; breakdown?: { close_likelihood?: string } };
type Niche = { id: string; name: string; demand_score: number };
type HuntStatus = { settings: { onboarded: boolean }; qualified: Qualified[] };

const KPI_TONES = ["kpi-pink", "kpi-orange", "kpi-violet", "kpi-cyan", "kpi-lime", "kpi-blue"];
const CHART_COLORS = ["#f472b6", "#fb923c", "#a78bfa", "#38bdf8", "#34d399", "#f97316"];

export default function OverviewPage() {
  const [data, setData] = useState<Analytics | null>(null);
  const [qualified, setQualified] = useState<Qualified[]>([]);
  const [niches, setNiches] = useState<Niche[]>([]);
  const [hunt, setHunt] = useState<HuntStatus | null>(null);

  useEffect(() => {
    api<Analytics>("/api/analytics").then(setData).catch(() => setData(null));
    api<Qualified[]>("/api/qualified").then(setQualified).catch(() => setQualified([]));
    api<Niche[]>("/api/demand-radar").then(setNiches).catch(() => setNiches([]));
    api<HuntStatus>("/api/hunt").then(setHunt).catch(() => setHunt(null));
  }, []);

  if (!data) return <div className="grid gap-4 md:grid-cols-3">{Array.from({ length: 6 }).map((_, index) => <Skeleton key={index} className="h-28" />)}</div>;

  const hot = qualified.filter((lead) => lead.score >= 90).length;
  const kpis = [
    ["Qualified leads", qualified.length],
    ["Proof-backed issues", data.kpis.signals || 0],
    ["Drafts awaiting approval", data.kpis.pending_drafts || 0],
    ["Replies", data.kpis.replies || 0],
    ["Meetings booked", data.funnel.find((item) => item.label.toLowerCase().includes("meet"))?.value || 0],
    ["Pipeline value", (qualified.length || 0) * 6000],
  ] as const;

  return (
    <div className="grid gap-5">
      <PageHeader title="Overview" description={data ? undefined : ""} />
      <motion.section initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} className="relative overflow-hidden rounded-[28px] p-6 text-white md:p-8">
        <MeshGradient className="absolute inset-0" />
        <div className="relative z-10">
          <p className="text-xs uppercase tracking-[0.18em] text-white/80">Command center</p>
          <h2 className="font-display mt-2 text-4xl md:text-5xl">{qualified.length} qualified leads ready, {hot} hot</h2>
          <p className="mt-3 max-w-2xl text-sm text-white/90">Start a hunt to pull public pain, hiring, and RFP signals. Only proof-backed leads stay qualified.</p>
        </div>
      </motion.section>

      {(!hunt?.settings.onboarded || qualified.length === 0) && <HuntWizard />}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {kpis.map(([label, value], index) => (
          <motion.div key={label} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.04, type: "spring" }}>
            <Card className={KPI_TONES[index]}>
              <div className="text-sm text-muted-foreground">{label}</div>
              <div className="mt-1 font-display text-4xl tabular-nums"><CountUp value={Number(value)} /></div>
              <div className="mt-3 h-10">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={(data.sparklines.signals || []).map((point, pointIndex) => ({ pointIndex, point }))}>
                    <Area dataKey="point" stroke="#db2777" fill="#fb923c" fillOpacity={0.35} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </motion.div>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-[1.1fr_0.9fr]">
        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-display text-2xl">Hot leads</h2>
            <Link href="/qualified" className="text-sm text-fuchsia-600">View all</Link>
          </div>
          <div className="grid gap-2">
            {qualified.length === 0 && <p className="text-sm text-muted-foreground">No qualified leads yet. Run a hunt to fill this list.</p>}
            {qualified.slice(0, 5).map((lead) => (
              <Link key={lead.id} href={`/dossier/${lead.id}`} className="flex items-center gap-3 rounded-xl border border-border px-3 py-2 hover:bg-muted">
                {lead.company_domain ? <img src={`https://www.google.com/s2/favicons?domain=${lead.company_domain}&sz=64`} alt="" className="h-8 w-8 rounded-lg bg-white" /> : <div className="grid h-8 w-8 place-items-center rounded-lg bg-fuchsia-100 text-xs">{lead.company_name.slice(0, 2)}</div>}
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{lead.company_name}</div>
                  <div className="truncate text-xs text-muted-foreground">{lead.service_interest}</div>
                </div>
                <Pill tone="green">{lead.score}</Pill>
                <Pill tone="amber">{lead.breakdown?.close_likelihood || "Medium"}</Pill>
              </Link>
            ))}
          </div>
        </Card>
        <Card>
          <h2 className="font-display mb-3 text-2xl">Demand Radar</h2>
          <div className="h-56">
            <ResponsiveContainer>
              <BarChart data={niches.slice(0, 6).map((niche) => ({ name: niche.name.split(" ")[0], value: niche.demand_score }))}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip />
                <Bar dataKey="value" radius={[8, 8, 0, 0]}>
                  {niches.slice(0, 6).map((niche, index) => <Cell key={niche.id} fill={CHART_COLORS[index % CHART_COLORS.length]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_280px]">
        <Card>
          <h2 className="font-display mb-3 text-2xl">Funnel</h2>
          <div className="h-56">
            <ResponsiveContainer>
              <BarChart data={data.funnel}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="label" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="value" radius={[8, 8, 0, 0]}>
                  {data.funnel.map((item, index) => <Cell key={item.label} fill={CHART_COLORS[index % CHART_COLORS.length]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <h2 className="font-display mb-3 text-2xl">Signal origins</h2>
          <LazyScene points={18} />
        </Card>
      </div>

      <Card>
        <h2 className="font-display mb-3 text-2xl">Activity</h2>
        <ol className="grid gap-2 border-l border-border pl-4 text-sm">
          {data.activity.length === 0 && <li className="text-muted-foreground">No activity yet. Run a hunt to start the timeline.</li>}
          {data.activity.slice(0, 8).map((item, index) => (
            <li key={index}><span className="font-medium">{item.contact_name}</span> · {item.activity_type} · {item.note}</li>
          ))}
        </ol>
      </Card>
    </div>
  );
}

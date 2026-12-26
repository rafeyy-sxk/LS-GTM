"use client";

import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, Skeleton } from "@/components/ui";
import { CountUp } from "@/components/count-up";
import { LazyScene } from "@/components/lazy-scene";
import { api } from "@/lib/api";
import { motion } from "framer-motion";

type Analytics = {
  kpis: Record<string, number>;
  days: string[];
  sparklines: { signals: number[]; sends: number[] };
  funnel: { label: string; value: number }[];
  signals_by_source: Record<string, number[]>;
  stages: Record<string, number>;
  sentiment: Record<string, number>;
  send_gauge: { sent_today: number; cap: number };
  activity: { contact_name: string; activity_type: string; note: string; created_at: string }[];
};

const COLORS = ["#0f766e", "#0369a1", "#b45309", "#7c3aed", "#be123c", "#334155"];

export default function OverviewPage() {
  const [data, setData] = useState<Analytics | null>(null);
  const [range, setRange] = useState(14);

  useEffect(() => {
    api<Analytics>("/api/analytics").then(setData).catch(() => setData(null));
  }, []);

  if (!data) {
    return (
      <div className="grid gap-4 md:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <Skeleton key={index} className="h-28" />
        ))}
      </div>
    );
  }

  const start = Math.max(0, data.days.length - range);
  const sourceSeries = data.days.slice(start).map((day, index) => {
    const row: Record<string, string | number> = { day: day.slice(5) };
    for (const [source, values] of Object.entries(data.signals_by_source)) row[source] = values[start + index] || 0;
    return row;
  });
  const stageData = Object.entries(data.stages).map(([name, value]) => ({ name, value }));
  const sentimentData = Object.entries(data.sentiment).map(([name, value]) => ({ name, value }));
  const gauge = Math.min(100, Math.round((data.send_gauge.sent_today / Math.max(data.send_gauge.cap, 1)) * 100));

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-[var(--muted)]">Live pipeline health from signals, leads, sends, and replies. Press ⌘K to jump.</p>
        </div>
        <label className="text-sm">
          Date range
          <select className="ml-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1" value={range} onChange={(event) => setRange(Number(event.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={14}>Last 14 days</option>
          </select>
        </label>
      </div>
      <div className="mb-4">
        <LazyScene points={data.kpis.signals} />
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {[
          ["Signals", data.kpis.signals, data.sparklines.signals],
          ["Qualified", data.kpis.qualified_signals, data.sparklines.signals],
          ["Leads", data.kpis.leads, data.sparklines.sends],
          ["Replies", data.kpis.replies, data.sparklines.sends],
        ].map(([label, value, series]) => (
          <motion.div key={String(label)} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <Card>
            <div className="text-sm text-[var(--muted)]">{label}</div>
            <div className="mt-1 text-3xl font-semibold"><CountUp value={value as number} /></div>
            <div className="mt-3 h-10">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={(series as number[]).map((point, index) => ({ index, point }))}>
                  <Area dataKey="point" stroke="#0f766e" fill="#99f6e4" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Card>
          </motion.div>
        ))}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Pipeline funnel</h2>
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={data.funnel}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="label" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="value" fill="#0f766e" radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Signals over time by source</h2>
          <div className="h-64">
            <ResponsiveContainer>
              <AreaChart data={sourceSeries}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="day" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                {Object.keys(data.signals_by_source).map((source, index) => (
                  <Area key={source} dataKey={source} stackId="1" stroke={COLORS[index % COLORS.length]} fill={COLORS[index % COLORS.length]} />
                ))}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Lead stages</h2>
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={stageData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85}>
                  {stageData.map((entry, index) => (
                    <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Reply sentiment</h2>
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={sentimentData}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="value" fill="#0369a1" radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[280px_1fr]">
        <Card>
          <h2 className="text-sm font-semibold">Sends today vs cap</h2>
          <div className="mt-4 text-3xl font-semibold">{data.send_gauge.sent_today} / {data.send_gauge.cap}</div>
          <div className="mt-3 h-3 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
            <div className="h-full bg-teal-600" style={{ width: `${gauge}%` }} />
          </div>
        </Card>
        <Card>
          <h2 className="mb-3 text-sm font-semibold">Recent activity</h2>
          <ul className="grid gap-2 text-sm">
            {data.activity.length === 0 && <li className="text-[var(--muted)]">No activity yet.</li>}
            {data.activity.map((item, index) => (
              <li key={index} className="rounded-xl border border-[var(--border)] px-3 py-2">
                <span className="font-medium">{item.contact_name}</span> · {item.activity_type} · {item.note}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

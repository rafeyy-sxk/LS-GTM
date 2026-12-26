"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, PageHeader, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Niche = {
  id: string;
  name: string;
  description: string;
  demand_score: number;
  signal_volume: number;
  growth_7d: number;
  growth_30d: number;
  quality: number;
  examples: { title: string; source_url: string }[];
};

export default function DemandPage() {
  const [rows, setRows] = useState<Niche[]>([]);
  useEffect(() => {
    api<Niche[]>("/api/demand-radar").then(setRows).catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div>
      <PageHeader title="Demand Radar" description="Niches ranked by live public signal volume, recency, and fit. Estimates only." />
      <Card className="mb-4">
        <div className="h-64">
          <ResponsiveContainer>
            <BarChart data={rows.slice(0, 8).map((row) => ({ name: row.name.split(" ")[0], value: row.demand_score }))}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="value" radius={[8, 8, 0, 0]}>
                {rows.slice(0, 8).map((row, index) => (
                  <Cell key={row.id} fill={["#f472b6", "#fb923c", "#a78bfa", "#38bdf8", "#34d399", "#f97316", "#e879f9", "#60a5fa"][index % 8]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <div className="grid gap-3">
        {rows.map((row) => (
          <Card key={row.id}>
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="font-medium">{row.name}</div>
                <p className="text-sm text-muted-foreground">{row.description}</p>
              </div>
              <div className="font-display text-3xl tabular-nums">{row.demand_score}</div>
            </div>
            <p className="mt-2 text-sm">Signals {row.signal_volume} · 7d {row.growth_7d} · 30d {row.growth_30d} · kept share {row.quality}%</p>
            <ul className="mt-2 grid gap-1 text-sm">
              {(row.examples || []).map((example) => (
                <li key={example.source_url}><a className="text-fuchsia-600 underline" href={example.source_url}>{example.title}</a></li>
              ))}
            </ul>
            <button
              className={`${cnButton("quiet")} mt-3`}
              type="button"
              onClick={async () => {
                await api("/api/presets", { method: "POST", body: JSON.stringify({ name: `Hunt ${row.name}`, filters: { niche: row.id, min_score: 80 } }) });
                await api("/api/onboarding", { method: "POST", body: JSON.stringify({ niches: [row.id], onboarded: true }) });
                toast.success(`Saved a hunt preset for ${row.name}`);
              }}
            >
              Hunt this niche
            </button>
          </Card>
        ))}
      </div>
    </div>
  );
}

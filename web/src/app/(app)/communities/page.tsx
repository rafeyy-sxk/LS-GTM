"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BrandLogo } from "@/components/brand-assets";
import { Card, PageHeader, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Community = {
  community_id: string;
  name: string;
  adapter: string;
  url: string;
  enabled: boolean;
  last_status: string;
  last_run_at?: string;
  signal_count: number;
  qualified_yield: number;
  last_error?: string;
};

export default function CommunitiesPage() {
  const [rows, setRows] = useState<Community[]>([]);
  async function refresh() {
    setRows(await api<Community[]>("/api/communities"));
  }
  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div>
      <PageHeader
        title="Communities"
        description="Public sources only. Switch off low-yield communities."
        icon="people"
        actions={<button className={cnButton("primary")} type="button" onClick={async () => { await api("/api/communities/run", { method: "POST", body: "{}" }); await refresh(); }}>Run enabled sources</button>}
      />
      <div className="grid gap-3">
        {rows.map((row) => (
          <Card key={row.community_id}>
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <BrandLogo source={row.community_id} size={28} />
                <div>
                  <div className="font-medium">{row.name}</div>
                  <div className="text-sm text-muted-foreground">{row.adapter} · {row.url}</div>
                </div>
              </div>
              <Pill tone={row.enabled ? "green" : "slate"}>{row.enabled ? "on" : "off"}</Pill>
            </div>
            <p className="mt-2 text-sm">Health {row.last_status} · signals {row.signal_count} · kept {row.qualified_yield}</p>
            {row.last_error && <p className="text-sm text-muted-foreground">{row.last_error}</p>}
            <button
              className={`${cnButton("quiet")} mt-3`}
              type="button"
              onClick={async () => {
                await api("/api/communities", { method: "POST", body: JSON.stringify({ ...row, enabled: !row.enabled }) });
                await refresh();
              }}
            >
              {row.enabled ? "Switch off" : "Switch on"}
            </button>
          </Card>
        ))}
      </div>
    </div>
  );
}

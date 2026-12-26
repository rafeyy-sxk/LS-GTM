"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BrandLogo, EmptyState } from "@/components/brand-assets";
import { Card, PageHeader, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type CallTask = { id: number; lead_id: number; phone: string; script: string; outcome: string; status: string };

export default function CallsPage() {
  const [tasks, setTasks] = useState<CallTask[]>([]);
  async function refresh() {
    setTasks(await api<CallTask[]>("/api/calls"));
  }
  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div>
      <PageHeader
        title="Call list"
        description="Manual calls from public contact details only."
        icon="phone"
        actions={<button className={cnButton("primary")} type="button" onClick={async () => { await api("/api/calls/build", { method: "POST", body: "{}" }); await refresh(); }}>Build today’s list</button>}
      />
      <div className="mb-4 flex items-center gap-2 text-sm"><BrandLogo source="twilio" size={22} /> Twilio</div>
      <div className="grid gap-3">
        {tasks.length === 0 && <EmptyState icon="phone" title="No call tasks yet" detail="Build the list from public contact details only." />}
        {tasks.map((task) => (
          <Card key={task.id}>
            <div className="flex items-center gap-2 font-medium"><BrandLogo source="twilio" size={18} />{task.phone || "No public phone found"}</div>
            <p className="mt-2 text-sm">{task.script}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {["no_answer", "callback", "interested", "not_interested"].map((outcome) => (
                <button key={outcome} className={cnButton("quiet")} type="button" onClick={async () => { await api(`/api/calls/${task.id}/outcome`, { method: "POST", body: JSON.stringify({ outcome }) }); toast.success(outcome); await refresh(); }}>
                  {outcome.replace("_", " ")}
                </button>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

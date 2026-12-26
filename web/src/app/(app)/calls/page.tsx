"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, cnButton } from "@/components/ui";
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
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Call list</h1>
        <button className={cnButton("primary")} type="button" onClick={async () => { await api("/api/calls/build", { method: "POST", body: "{}" }); await refresh(); }}>
          Build today’s list
        </button>
      </div>
      <div className="grid gap-3">
        {tasks.length === 0 && <Card>No call tasks yet. Build the list from public contact details only.</Card>}
        {tasks.map((task) => (
          <Card key={task.id}>
            <div className="font-medium">{task.phone || "No public phone found"}</div>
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

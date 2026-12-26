"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Task = { id: number; lead_id: number; profile_url: string; connection_note: string; dm_text: string; status: string };

export default function LinkedInPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  async function refresh() {
    setTasks(await api<Task[]>("/api/linkedin/tasks"));
  }
  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div>
      <h1 className="mb-2 text-2xl font-semibold">LinkedIn tasks</h1>
      <p className="mb-4 text-sm text-[var(--muted)]">Manual only. Copy the note, open the profile, and mark the status yourself. No scraping or automation.</p>
      <div className="grid gap-3">
        {tasks.length === 0 && <Card>No LinkedIn tasks yet. Create one from a lead drawer.</Card>}
        {tasks.map((task) => (
          <Card key={task.id}>
            <p className="text-sm">{task.connection_note}</p>
            <p className="mt-2 text-sm text-[var(--muted)]">{task.dm_text}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button className={cnButton("quiet")} type="button" onClick={() => navigator.clipboard.writeText(task.connection_note)}>Copy note</button>
              {task.profile_url && <a className={cnButton("quiet")} href={task.profile_url} target="_blank" rel="noreferrer">Open profile</a>}
              <button className={cnButton("primary")} type="button" onClick={async () => { await api(`/api/linkedin/tasks/${task.id}/status`, { method: "POST", body: JSON.stringify({ status: "sent" }) }); await refresh(); }}>Mark sent</button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

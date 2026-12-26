"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BrandLogo, EmptyState } from "@/components/brand-assets";
import { Card, PageHeader, cnButton } from "@/components/ui";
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
      <PageHeader title="LinkedIn tasks" description="Manual only. Copy the note, open the profile, and mark the status yourself. No scraping or automation." icon="people" />
      <div className="mb-4 flex items-center gap-2 text-sm"><BrandLogo source="linkedin" size={22} /> LinkedIn</div>
      <div className="grid gap-3">
        {tasks.length === 0 && <EmptyState icon="people" title="No LinkedIn tasks yet" detail="Create one from a lead drawer." />}
        {tasks.map((task) => (
          <Card key={task.id}>
            <div className="mb-2 flex items-center gap-2 text-sm font-medium"><BrandLogo source="linkedin" size={18} /> LinkedIn</div>
            <p className="text-sm">{task.connection_note}</p>
            <p className="mt-2 text-sm text-muted-foreground">{task.dm_text}</p>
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

"use client";

import { DndContext, DragEndEvent, useDraggable, useDroppable } from "@dnd-kit/core";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card } from "@/components/ui";
import { api, type Lead } from "@/lib/api";

const STAGES = ["new", "researching", "qualified", "proposal", "won", "lost"];

function LeadCard({ lead }: { lead: Lead }) {
  const { attributes, listeners, setNodeRef, transform } = useDraggable({ id: String(lead.id) });
  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      className="cursor-grab rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-sm shadow-sm"
      style={{ transform: transform ? `translate(${transform.x}px, ${transform.y}px)` : undefined }}
    >
      <div className="font-medium">{lead.contact_name}</div>
      <div className="text-xs text-[var(--muted)]">{lead.company_name}</div>
    </div>
  );
}

function Column({ stage, leads }: { stage: string; leads: Lead[] }) {
  const { setNodeRef } = useDroppable({ id: stage });
  return (
    <div ref={setNodeRef} className="min-h-72 rounded-2xl border border-[var(--border)] bg-black/[0.02] p-3 dark:bg-white/[0.02]">
      <div className="mb-3 text-xs font-semibold uppercase tracking-wide text-[var(--muted)]">{stage}</div>
      <div className="grid gap-2">
        {leads.map((lead) => (
          <LeadCard key={lead.id} lead={lead} />
        ))}
      </div>
    </div>
  );
}

export default function PipelinePage() {
  const [leads, setLeads] = useState<Lead[]>([]);

  useEffect(() => {
    api<{ leads: Lead[] }>("/api/leads?page_size=100").then((result) => setLeads(result.leads));
  }, []);

  async function onDragEnd(event: DragEndEvent) {
    const leadId = Number(event.active.id);
    const stage = String(event.over?.id || "");
    if (!leadId || !STAGES.includes(stage)) return;
    try {
      await api(`/api/leads/${leadId}/stage`, { method: "POST", body: JSON.stringify({ stage }) });
      setLeads((current) => current.map((lead) => (lead.id === leadId ? { ...lead, stage } : lead)));
      toast.success(`Moved to ${stage}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Stage change blocked by pipeline rules");
    }
  }

  return (
    <div>
      <h1 className="mb-2 text-2xl font-semibold">Pipeline board</h1>
      <p className="mb-4 text-sm text-[var(--muted)]">Drag cards between stages. Illegal transitions stay blocked by the API.</p>
      <DndContext onDragEnd={onDragEnd}>
        <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
          {STAGES.map((stage) => (
            <Column key={stage} stage={stage} leads={leads.filter((lead) => lead.stage === stage)} />
          ))}
        </div>
      </DndContext>
      {leads.length === 0 && <Card className="mt-4">No leads yet.</Card>}
    </div>
  );
}

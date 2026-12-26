"use client";

import { DndContext, DragEndEvent, useDraggable, useDroppable } from "@dnd-kit/core";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, PageHeader } from "@/components/ui";
import { api, type Lead } from "@/lib/api";
import { celebrate } from "@/lib/celebrate";

const STAGES = ["new", "researching", "qualified", "proposal", "won", "lost"];
const TONES = ["bg-pink-100", "bg-orange-100", "bg-violet-100", "bg-cyan-100", "bg-lime-100", "bg-rose-100"];

function LeadCard({ lead }: { lead: Lead }) {
  const { attributes, listeners, setNodeRef, transform } = useDraggable({ id: String(lead.id) });
  return (
    <div
      ref={setNodeRef}
      {...listeners}
      {...attributes}
      className="cursor-grab rounded-xl border border-border bg-card p-3 text-sm shadow-sm"
      style={{ transform: transform ? `translate(${transform.x}px, ${transform.y}px)` : undefined }}
    >
      <div className="font-medium">{lead.contact_name}</div>
      <div className="text-xs text-muted-foreground">{lead.company_name}</div>
    </div>
  );
}

function Column({ stage, leads, tone }: { stage: string; leads: Lead[]; tone: string }) {
  const { setNodeRef } = useDroppable({ id: stage });
  return (
    <div ref={setNodeRef} className={`min-h-72 rounded-2xl border border-border p-3 ${tone} dark:bg-muted`}>
      <div className="mb-3 text-xs font-semibold uppercase tracking-wide">{stage}</div>
      <div className="grid gap-2">
        {leads.map((lead) => <LeadCard key={lead.id} lead={lead} />)}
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
      if (stage === "won") celebrate();
      toast.success(`Moved to ${stage}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Stage change blocked by pipeline rules");
    }
  }

  return (
    <div>
      <PageHeader title="Pipeline board" description="Drag cards between stages. Illegal transitions stay blocked by the API." icon="briefcase" />
      <DndContext onDragEnd={onDragEnd}>
        <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
          {STAGES.map((stage, index) => (
            <Column key={stage} stage={stage} tone={TONES[index]} leads={leads.filter((lead) => lead.stage === stage)} />
          ))}
        </div>
      </DndContext>
      {leads.length === 0 && <Card className="mt-4">No leads yet. Run a hunt to fill the board.</Card>}
    </div>
  );
}

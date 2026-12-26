"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, PageHeader, Pill } from "@/components/ui";
import { HuntWizard } from "@/components/hunt-wizard";
import { api } from "@/lib/api";

type Qualified = {
  id: number;
  contact_name: string;
  company_name: string;
  company_domain?: string;
  score: number;
  service_interest: string;
  breakdown?: Record<string, number | string>;
};

export default function QualifiedPage() {
  const [leads, setLeads] = useState<Qualified[]>([]);
  useEffect(() => {
    api<Qualified[]>("/api/qualified").then(setLeads).catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div>
      <PageHeader title="Qualified leads" description="High-intent leads with a win score of 80 or higher. Close likelihood is an estimate, not a certainty." />
      {leads.length === 0 && <div className="mb-4"><HuntWizard /></div>}
      <div className="grid gap-3">
        {leads.map((lead) => (
          <Card key={lead.id}>
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                {lead.company_domain && <img src={`https://www.google.com/s2/favicons?domain=${lead.company_domain}&sz=64`} alt="" className="h-9 w-9 rounded-lg bg-white" />}
                <div>
                  <div className="font-medium">{lead.company_name}</div>
                  <div className="text-sm text-muted-foreground">{lead.service_interest}</div>
                </div>
              </div>
              <div className="text-right">
                <Pill tone="green">{lead.score}</Pill>
                <div className="mt-1 text-xs text-muted-foreground">Close {String(lead.breakdown?.close_likelihood || "Low")} · proof {String(lead.breakdown?.proof_strength || 0)}</div>
              </div>
            </div>
            <Link className="mt-3 inline-block text-sm font-medium text-fuchsia-600 underline" href={`/dossier/${lead.id}`}>Open dossier</Link>
          </Card>
        ))}
      </div>
    </div>
  );
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { EmptyState, SourceChip } from "@/components/brand-assets";
import { Card, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";

type Qualified = { id: number; company_name: string; company_domain?: string; score: number; service_interest: string; source?: string };

export default function DossiersPage() {
  const [leads, setLeads] = useState<Qualified[]>([]);
  useEffect(() => {
    api<Qualified[]>("/api/qualified").then(setLeads).catch(() => setLeads([]));
  }, []);
  return (
    <div>
      <PageHeader title="Dossiers" description="Proof-backed company records for qualified leads." icon="folder" />
      <div className="grid gap-3 md:grid-cols-2">
        {leads.length === 0 && <EmptyState icon="folder" title="No dossiers yet" detail="Qualified leads appear here with their evidence." />}
        {leads.map((lead) => (
          <Link key={lead.id} href={`/dossier/${lead.id}`}>
            <Card className="hover-lift">
              <div className="flex items-center gap-3">
                {lead.company_domain && <img src={`https://www.google.com/s2/favicons?domain=${lead.company_domain}&sz=64`} alt="" className="h-8 w-8 rounded-lg bg-white" />}
                <div>
                  <div className="font-medium">{lead.company_name}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                    <span>{lead.service_interest} · score {lead.score}</span>
                    <SourceChip source={lead.source} />
                  </div>
                </div>
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}

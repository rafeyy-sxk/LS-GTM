"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { EmptyState, Icon3D, SourceChip } from "@/components/brand-assets";
import { sourceFromUrl } from "@/lib/brand";
import { Card, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Evidence = { claim: string; category: string; source_url: string; snippet: string; method: string; confidence: number; fetched_at?: string };
type Dossier = {
  lead: { id: number; company_name: string; company_domain?: string; contact_name: string; email?: string };
  signal: { role_title: string; source_url: string; snippet: string; compensation: string; posted_at: string; remote_status: string; signal_type?: string; source?: string } | null;
  snapshot?: { company?: string; domain?: string; stack?: string[]; roles?: string[] };
  people: { name: string; role: string; linkedin_url: string; source_url: string }[];
  evidence: Evidence[];
  score: { score: number; breakdown_json?: string; breakdown?: Record<string, string | number> } | null;
  offer: { issue: string; proof: { claim: string; source_url: string }[]; plan: string[]; benchmark: string; price_low: number; price_high: number; guarantee: string } | null;
};
type Brief = {
  company?: string;
  hiring_need?: string;
  questions?: string[];
  objections?: string[];
  people?: { name: string; role: string }[];
  issues?: Evidence[];
  offer?: Dossier["offer"];
};

const TABS = ["Signal", "Company", "People", "Issues & Proof", "Offer", "Call Brief", "Activity"] as const;

function hostOf(url: string) {
  try { return new URL(url).hostname; } catch { return ""; }
}

export default function DossierPage() {
  const params = useParams<{ id: string }>();
  const [tab, setTab] = useState<(typeof TABS)[number]>("Signal");
  const [data, setData] = useState<Dossier | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);

  useEffect(() => {
    api<Dossier>(`/api/leads/${params.id}/dossier`).then(setData).catch((error: Error) => toast.error(error.message));
  }, [params.id]);

  if (!data) return <Card>Loading dossier…</Card>;
  const breakdown = data.score?.breakdown || (() => {
    try { return JSON.parse(data.score?.breakdown_json || "{}"); } catch { return {}; }
  })();
  const score = data.score?.score || 0;

  return (
    <div className="grid gap-4 print:bg-white">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Lead dossier</p>
          <h1 className="page-title">{data.lead.company_name}</h1>
          <p className="text-sm text-muted-foreground">{data.lead.contact_name} · {data.lead.email || "No verified email yet"}</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Icon3D name="target" size={48} />
            <div className="text-3xl font-medium tabular-nums">{score}</div>
          </div>
          <button className={cnButton("quiet")} type="button" onClick={() => window.print()}>Print brief</button>
        </div>
      </div>
      <div className="grid gap-2 md:grid-cols-3">
        {Object.entries(breakdown).filter(([key]) => !["close_note", "threshold"].includes(key)).slice(0, 6).map(([key, value]) => (
          <div key={key} className="rounded-xl border border-border px-3 py-2 text-sm">
            <div className="text-xs text-muted-foreground">{key.replaceAll("_", " ")}</div>
            <div className="font-medium tabular-nums">{String(value)}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-2 print:hidden">
        {TABS.map((item) => (
          <button key={item} className={cnButton(tab === item ? "primary" : "quiet")} type="button" onClick={() => setTab(item)}>{item}</button>
        ))}
      </div>
      {tab === "Signal" && (
        <Card className="group">
          <div className="flex items-start justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone="amber">{data.signal?.signal_type || "signal"}</Pill>
              <SourceChip source={data.signal?.source || sourceFromUrl(data.signal?.source_url)} />
            </div>
            <Icon3D name="radar" size={48} />
          </div>
          <h2 className="mt-3 text-xl font-semibold">{data.signal?.role_title || "No public signal stored"}</h2>
          <p className="mt-2 text-sm">{data.signal?.snippet}</p>
          {data.signal?.source_url && <a className="mt-3 inline-block text-sm text-[#7C5CFF]" href={data.signal.source_url}>Open source</a>}
        </Card>
      )}
      {tab === "Company" && (
        <Card>
          <h2 className="font-display text-2xl">{data.lead.company_name}</h2>
          <p className="mt-2 text-sm text-muted-foreground">{data.snapshot?.domain || data.lead.company_domain || "No domain stored yet"}</p>
          <p className="mt-3 text-sm">Stack: {(data.snapshot?.stack || []).join(", ") || "No public stack fingerprint yet"}</p>
          <p className="mt-2 text-sm text-muted-foreground">Website checks stay supporting evidence only.</p>
        </Card>
      )}
      {tab === "People" && (
        <div className="grid gap-3 md:grid-cols-2">
          {data.people.length === 0 && <Card>No named decision-maker stored yet.</Card>}
          {data.people.map((person) => (
            <Card key={person.name}>
              <div className="font-medium">{person.name}</div>
              <div className="text-sm text-muted-foreground">{person.role}</div>
              {person.linkedin_url && <a className="text-sm text-[#7C5CFF]" href={person.linkedin_url}>LinkedIn URL</a>}
            </Card>
          ))}
        </div>
      )}
      {tab === "Issues & Proof" && (
        <div className="grid gap-3">
          {data.evidence.length === 0 && <EmptyState icon="magnifier" title="No sourced proof stored yet" />}
          {data.evidence.map((item, index) => (
            <Card key={`${item.source_url}-${index}`} className="hover-lift group">
              <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-muted-foreground">
                {index === 0 && <Icon3D name="magnifier" size={36} />}
                {hostOf(item.source_url) && <img src={`https://www.google.com/s2/favicons?domain=${hostOf(item.source_url)}&sz=32`} alt="" className="h-4 w-4" />}
                {item.category} · {item.confidence}
                {item.fetched_at && <span>· {item.fetched_at.slice(0, 10)}</span>}
              </div>
              <div className="mt-2 font-medium">{item.claim}</div>
              <blockquote className="mt-2 border-l-2 border-orange-400 pl-3 text-sm text-muted-foreground">{item.snippet}</blockquote>
              <a className="mt-2 inline-block text-sm text-[#7C5CFF]" href={item.source_url}>Proof link</a>
            </Card>
          ))}
        </div>
      )}
      {tab === "Offer" && data.offer && (
        <Card className="hover-lift border-beam group">
          <div className="mb-3 flex items-center gap-2"><Icon3D name="money-bag" size={48} /><span className="font-medium">Offer</span></div>
          <p>{data.offer.issue}</p>
          <ul className="mt-3 list-disc pl-5 text-sm">{data.offer.plan.map((step) => <li key={step}>{step}</li>)}</ul>
          <p className="mt-3 text-sm">Benchmark: {data.offer.benchmark}</p>
          <p className="font-display text-3xl tabular-nums">${data.offer.price_low}–${data.offer.price_high}</p>
          <p className="mt-2 font-medium">{data.offer.guarantee}</p>
        </Card>
      )}
      {tab === "Call Brief" && (
        <Card className="group">
          <div className="mb-3 flex items-center gap-2"><Icon3D name="handshake" size={48} /><span className="font-medium">Call brief</span></div>
          <button className={cnButton("primary")} type="button" onClick={async () => setBrief(await api<Brief>(`/api/leads/${params.id}/brief`))}>Load call brief</button>
          {brief && (
            <div className="mt-4 grid gap-3 text-sm">
              <p className="font-medium">{brief.company}</p>
              <p>{brief.hiring_need}</p>
              <div>
                <div className="font-medium">Questions</div>
                <ul className="list-disc pl-5">{(brief.questions || []).map((item) => <li key={item}>{item}</li>)}</ul>
              </div>
              <div>
                <div className="font-medium">Objections</div>
                <ul className="list-disc pl-5">{(brief.objections || []).map((item) => <li key={item}>{item}</li>)}</ul>
              </div>
            </div>
          )}
        </Card>
      )}
      {tab === "Activity" && <Card>Outreach stays draft-only until each message is approved.</Card>}
    </div>
  );
}

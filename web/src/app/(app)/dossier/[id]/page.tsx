"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Evidence = { claim: string; category: string; source_url: string; snippet: string; method: string; confidence: number; fetched_at?: string };
type Dossier = {
  lead: { id: number; company_name: string; company_domain?: string; contact_name: string; email?: string };
  signal: { role_title: string; source_url: string; snippet: string; compensation: string; posted_at: string; remote_status: string; signal_type?: string } | null;
  people: { name: string; role: string; linkedin_url: string; source_url: string }[];
  evidence: Evidence[];
  score: { score: number; breakdown_json?: string; breakdown?: Record<string, string | number> } | null;
  offer: { issue: string; proof: { claim: string; source_url: string }[]; plan: string[]; benchmark: string; price_low: number; price_high: number; guarantee: string } | null;
};

const TABS = ["Signal", "Company", "People", "Issues & Proof", "Offer", "Call Brief", "Activity"] as const;

function hostOf(url: string) {
  try { return new URL(url).hostname; } catch { return ""; }
}

export default function DossierPage() {
  const params = useParams<{ id: string }>();
  const [tab, setTab] = useState<(typeof TABS)[number]>("Signal");
  const [data, setData] = useState<Dossier | null>(null);
  const [brief, setBrief] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    api<Dossier>(`/api/leads/${params.id}/dossier`).then(setData).catch((error: Error) => toast.error(error.message));
  }, [params.id]);

  if (!data) return <Card>Loading dossier…</Card>;
  const breakdown = data.score?.breakdown || (() => {
    try { return JSON.parse(data.score?.breakdown_json || "{}"); } catch { return {}; }
  })();
  const score = data.score?.score || 0;

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Lead dossier</p>
          <h1 className="page-title">{data.lead.company_name}</h1>
          <p className="text-sm text-muted-foreground">{data.lead.contact_name} · {data.lead.email || "No verified email yet"}</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="grid h-16 w-16 place-items-center rounded-full bg-gradient-to-br from-pink-500 via-orange-400 to-violet-500 font-display text-xl text-white">{score}</div>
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
      <div className="flex flex-wrap gap-2">
        {TABS.map((item) => (
          <button key={item} className={cnButton(tab === item ? "primary" : "quiet")} type="button" onClick={() => setTab(item)}>{item}</button>
        ))}
      </div>
      {tab === "Signal" && (
        <Card>
          <Pill>{data.signal?.signal_type || "signal"}</Pill>
          <h2 className="mt-3 text-xl font-semibold">{data.signal?.role_title || "No public signal stored"}</h2>
          <p className="mt-2 text-sm">{data.signal?.snippet}</p>
          {data.signal?.source_url && <a className="mt-3 inline-block text-sm text-cyan-400 underline" href={data.signal.source_url}>Open source</a>}
        </Card>
      )}
      {tab === "Company" && <Card>Company snapshot for {data.lead.company_name}. Website checks stay supporting evidence only.</Card>}
      {tab === "People" && (
        <div className="grid gap-3 md:grid-cols-2">
          {data.people.length === 0 && <Card>No named decision-maker stored yet.</Card>}
          {data.people.map((person) => (
            <Card key={person.name}>
              <div className="font-medium">{person.name}</div>
              <div className="text-sm text-muted-foreground">{person.role}</div>
              {person.linkedin_url && <a className="text-sm text-cyan-400 underline" href={person.linkedin_url}>LinkedIn URL</a>}
            </Card>
          ))}
        </div>
      )}
      {tab === "Issues & Proof" && (
        <div className="grid gap-3">
          {data.evidence.map((item, index) => (
            <Card key={`${item.source_url}-${index}`} className="hover-lift">
              <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-muted-foreground">
                {hostOf(item.source_url) && <img src={`https://www.google.com/s2/favicons?domain=${hostOf(item.source_url)}&sz=32`} alt="" className="h-4 w-4" />}
                {item.category} · {item.confidence}
              </div>
              <div className="mt-2 font-medium">{item.claim}</div>
              <blockquote className="mt-2 border-l-2 border-cyan-400/50 pl-3 text-sm text-muted-foreground">{item.snippet}</blockquote>
              <a className="mt-2 inline-block text-sm text-cyan-400 underline" href={item.source_url}>Proof link</a>
            </Card>
          ))}
        </div>
      )}
      {tab === "Offer" && data.offer && (
        <Card className="hover-lift">
          <p>{data.offer.issue}</p>
          <ul className="mt-3 list-disc pl-5 text-sm">{data.offer.plan.map((step) => <li key={step}>{step}</li>)}</ul>
          <p className="mt-3 text-sm">Benchmark: {data.offer.benchmark}</p>
          <p className="text-2xl font-semibold tabular-nums">${data.offer.price_low}–${data.offer.price_high}</p>
          <p className="mt-2 font-medium">{data.offer.guarantee}</p>
        </Card>
      )}
      {tab === "Call Brief" && (
        <Card>
          <button className={cnButton("primary")} type="button" onClick={async () => setBrief(await api<Record<string, unknown>>(`/api/leads/${params.id}/brief`))}>Load call brief</button>
          {brief && <pre className="mt-3 whitespace-pre-wrap text-sm">{JSON.stringify(brief, null, 2)}</pre>}
        </Card>
      )}
      {tab === "Activity" && <Card>Outreach stays draft-only until each message is approved.</Card>}
    </div>
  );
}

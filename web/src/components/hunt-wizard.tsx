"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { celebrate } from "@/lib/celebrate";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui";

type Niche = { id: string; name: string };
type Community = { community_id: string; name: string; enabled: boolean };
type HuntStatus = {
  settings: { onboarded: boolean };
  run?: { status?: string } | null;
  steps: { source_id: string; label: string; status: string; signals_found: number; qualified: number; error: string }[];
};

export function HuntWizard() {
  const router = useRouter();
  const [niches, setNiches] = useState<Niche[]>([]);
  const [communities, setCommunities] = useState<Community[]>([]);
  const [selectedNiches, setSelectedNiches] = useState<string[]>([]);
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [workModes, setWorkModes] = useState<string[]>(["remote", "hybrid", "onsite"]);
  const [geography, setGeography] = useState("any");
  const [status, setStatus] = useState<HuntStatus | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    api<{ niches: Niche[]; communities: Community[]; settings: { onboarded: boolean } }>("/api/onboarding")
      .then((payload) => {
        setNiches(payload.niches);
        setCommunities(payload.communities);
        setSelectedNiches(payload.niches.slice(0, 6).map((item) => item.id));
        setSelectedSources(payload.communities.filter((item) => item.enabled).map((item) => `community:${item.community_id}`));
      })
      .catch((error: Error) => toast.error(error.message));
    api<HuntStatus>("/api/hunt").then(setStatus).catch(() => setStatus(null));
  }, []);

  async function runHunt() {
    setRunning(true);
    try {
      await api("/api/onboarding", {
        method: "POST",
        body: JSON.stringify({ niches: selectedNiches, sources: selectedSources, work_modes: workModes, geography, onboarded: true }),
      });
      let next = await api<HuntStatus>("/api/hunt/start", {
        method: "POST",
        body: JSON.stringify({ niches: selectedNiches, sources: selectedSources, work_modes: workModes, geography, live: true }),
      });
      setStatus(next);
      while (next.run?.status === "running") {
        next = await api<HuntStatus>("/api/hunt/step", { method: "POST", body: "{}" });
        setStatus(next);
      }
      celebrate();
      toast.success("Hunt finished");
      router.push("/qualified");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Hunt failed");
    } finally {
      setRunning(false);
    }
  }

  return (
    <Card className="border-beam">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-fuchsia-600">Start hunting</p>
      <h2 className="font-display mt-2 text-3xl">Pick where to look, then run the hunt.</h2>
      <p className="mt-2 text-sm text-muted-foreground">Nothing fetches until you start. Choose niches, sources, work mode, and geography.</p>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div>
          <div className="mb-2 text-sm font-medium">Niches</div>
          <div className="flex max-h-40 flex-wrap gap-2 overflow-auto">
            {niches.map((niche) => (
              <button
                key={niche.id}
                type="button"
                className={`rounded-full px-3 py-1 text-xs ${selectedNiches.includes(niche.id) ? "bg-fuchsia-600 text-white" : "bg-muted"}`}
                onClick={() => setSelectedNiches((current) => current.includes(niche.id) ? current.filter((id) => id !== niche.id) : [...current, niche.id])}
              >
                {niche.name}
              </button>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-2 text-sm font-medium">Sources</div>
          <div className="flex max-h-40 flex-wrap gap-2 overflow-auto">
            {communities.map((community) => {
              const id = `community:${community.community_id}`;
              return (
                <button
                  key={community.community_id}
                  type="button"
                  className={`rounded-full px-3 py-1 text-xs ${selectedSources.includes(id) ? "bg-orange-500 text-white" : "bg-muted"}`}
                  onClick={() => setSelectedSources((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id])}
                >
                  {community.name}
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-3 text-sm">
        {["remote", "hybrid", "onsite"].map((mode) => (
          <label key={mode} className="flex items-center gap-2">
            <input type="checkbox" checked={workModes.includes(mode)} onChange={() => setWorkModes((current) => current.includes(mode) ? current.filter((item) => item !== mode) : [...current, mode])} />
            {mode}
          </label>
        ))}
        <select className="rounded-lg border border-border bg-card px-2 py-1" value={geography} onChange={(event) => setGeography(event.target.value)} aria-label="Geography">
          <option value="any">Any geography</option>
          <option value="us">United States</option>
          <option value="uk">United Kingdom</option>
          <option value="eu">Europe</option>
        </select>
      </div>
      <Button className="shimmer-btn mt-5 h-12 px-6 text-base" onClick={runHunt} disabled={running}>
        {running ? "Running hunt…" : "Run hunt now"}
      </Button>
      {status?.steps?.length ? (
        <ul className="mt-4 grid gap-2 text-sm">
          {status.steps.map((step) => (
            <li key={step.source_id} className="flex items-center justify-between rounded-xl bg-muted px-3 py-2">
              <span>{step.label}</span>
              <span className="text-muted-foreground">{step.status} · {step.signals_found} signals · {step.qualified} kept</span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

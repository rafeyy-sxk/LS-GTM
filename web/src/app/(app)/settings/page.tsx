"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, PageHeader, cnButton } from "@/components/ui";
import { api, type Summary } from "@/lib/api";

type Keyword = { id: number; keyword: string; weight: number };
type Service = { service_id: string; name: string; keywords: string[]; pain_phrases: string[]; negative_phrases: string[]; budget_patterns: string[] };

export default function SettingsPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [keywords, setKeywords] = useState<Keyword[]>([]);
  const [domains, setDomains] = useState<{ domain: string; status: string }[]>([]);
  const [services, setServices] = useState<Service[]>([]);

  async function refresh() {
    setSummary(await api<Summary>("/api/summary"));
    setKeywords(await api<Keyword[]>("/api/keywords"));
    setDomains(await api<{ domain: string; status: string }[]>("/api/domains"));
    setServices(await api<Service[]>("/api/services"));
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  const controls = summary?.controls;
  return (
    <div className="grid gap-4">
      <PageHeader title="Settings" description="Sending caps, hunt defaults, and service profiles." icon="lock" />
      <Card>
        <h2 className="mb-3 font-semibold">Sending caps and mode</h2>
        <dl className="grid gap-3 text-sm md:grid-cols-2">
          <div><dt className="text-muted-foreground">Outreach mode</dt><dd>{controls?.outreach_mode || "—"}</dd></div>
          <div><dt className="text-muted-foreground">Inbox cap</dt><dd>{controls ? `${controls.sends_per_inbox_min}–${controls.sends_per_inbox_max}/day` : "—"}</dd></div>
          <div><dt className="text-muted-foreground">Discovery</dt><dd>{controls?.discovery_enabled ? "Enabled" : "Paused"}</dd></div>
          <div><dt className="text-muted-foreground">Cooldown</dt><dd>{controls?.reaudit_cooldown_days || 75} days</dd></div>
        </dl>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Hunt defaults</h2>
        <p className="text-sm text-muted-foreground">Change niches, sources, work mode, and geography from Overview before the next hunt. Cron continues the same hunt in short chunks.</p>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Niche keywords</h2>
        <form
          className="mb-3 flex gap-2"
          onSubmit={async (event) => {
            event.preventDefault();
            const keyword = String(new FormData(event.currentTarget).get("keyword") || "");
            await api("/api/keywords", { method: "POST", body: JSON.stringify({ keyword, weight: 12 }) });
            toast.success("Keyword saved");
            await refresh();
          }}
        >
          <input name="keyword" required className="flex-1 rounded-xl border border-border px-3 py-2 text-sm" placeholder="voice ai" />
          <button className={cnButton("primary")} type="submit">Add</button>
        </form>
        <div className="flex flex-wrap gap-2">
          {keywords.map((item) => (
            <span key={item.id} className="rounded-full bg-violet-100 px-3 py-1 text-xs text-violet-800 dark:bg-violet-950 dark:text-violet-100">{item.keyword}</span>
          ))}
        </div>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Sequence defaults</h2>
        <p className="text-sm text-muted-foreground">Approved email drafts create a 3-step sequence on day 0, day 3, and day 7. Sends stay blocked until each message is approved in draft-only mode.</p>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Domain health</h2>
        {domains.length === 0 && <p className="text-sm text-muted-foreground">No sending domains registered.</p>}
        {domains.map((domain) => (
          <div key={domain.domain} className="flex justify-between text-sm"><span>{domain.domain}</span><span>{domain.status}</span></div>
        ))}
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Service profile</h2>
        <div className="grid gap-3">
          {services.map((service) => (
            <form
              key={service.service_id}
              className="grid gap-2 rounded-xl border border-border p-3 text-sm"
              onSubmit={async (event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                await api(`/api/services/${service.service_id}`, {
                  method: "PATCH",
                  body: JSON.stringify({
                    name: String(form.get("name") || service.name),
                    keywords: String(form.get("keywords") || "").split(",").map((item) => item.trim()).filter(Boolean),
                    pain_phrases: String(form.get("pain") || "").split(",").map((item) => item.trim()).filter(Boolean),
                    negative_phrases: String(form.get("negative") || "").split(",").map((item) => item.trim()).filter(Boolean),
                    budget_patterns: String(form.get("budget") || "").split(",").map((item) => item.trim()).filter(Boolean),
                  }),
                });
                toast.success(`${service.name} saved`);
                await refresh();
              }}
            >
              <input name="name" defaultValue={service.name} className="rounded-xl border border-border px-3 py-2" />
              <input name="keywords" defaultValue={service.keywords.join(", ")} className="rounded-xl border border-border px-3 py-2" />
              <input name="pain" defaultValue={service.pain_phrases.join(", ")} className="rounded-xl border border-border px-3 py-2" />
              <input name="negative" defaultValue={(service.negative_phrases || []).join(", ")} className="rounded-xl border border-border px-3 py-2" />
              <input name="budget" defaultValue={(service.budget_patterns || []).join(", ")} className="rounded-xl border border-border px-3 py-2" />
              <button className={cnButton("primary")} type="submit">Save {service.name}</button>
            </form>
          ))}
        </div>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Pricing table</h2>
        <PricingEditor />
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">Account</h2>
        <p className="text-sm text-muted-foreground">The owner creates the only Supabase Auth user. This app does not offer public sign-up.</p>
      </Card>
    </div>
  );
}

function PricingEditor() {
  const [rows, setRows] = useState<{ service_id: string; label: string; price_low: number; price_high: number; benchmark: string }[]>([]);
  useEffect(() => {
    api<typeof rows>("/api/pricing").then(setRows).catch((error: Error) => toast.error(error.message));
  }, []);
  return (
    <div className="grid gap-3">
      {rows.map((row) => (
        <form
          key={row.service_id}
          className="grid gap-2 rounded-xl border border-border p-3 text-sm md:grid-cols-4"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            await api(`/api/pricing/${row.service_id}`, {
              method: "PATCH",
              body: JSON.stringify({
                price_low: Number(form.get("price_low")),
                price_high: Number(form.get("price_high")),
                benchmark: String(form.get("benchmark") || row.benchmark),
              }),
            });
            toast.success(`${row.label} saved`);
          }}
        >
          <div className="font-medium md:col-span-4">{row.label}</div>
          <input name="price_low" type="number" defaultValue={row.price_low} className="rounded-xl border border-border px-3 py-2" />
          <input name="price_high" type="number" defaultValue={row.price_high} className="rounded-xl border border-border px-3 py-2" />
          <input name="benchmark" defaultValue={row.benchmark} className="rounded-xl border border-border px-3 py-2 md:col-span-2" />
          <button className={cnButton("primary")} type="submit">Save price</button>
        </form>
      ))}
    </div>
  );
}

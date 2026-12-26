"use client";

import { FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, PageHeader, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Preset = { preset_id: string; name: string; filters: Record<string, unknown> };

export default function FiltersPage() {
  const [presets, setPresets] = useState<Preset[]>([]);

  async function refresh() {
    setPresets(await api<Preset[]>("/api/presets"));
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await api("/api/presets", {
      method: "POST",
      body: JSON.stringify({
        name: String(form.get("name") || ""),
        filters: {
          min_score: Number(form.get("min_score") || 80),
          geography: String(form.get("geography") || "any"),
          work_mode: String(form.get("work_mode") || "any"),
        },
      }),
    });
    toast.success("Preset saved");
    event.currentTarget.reset();
    await refresh();
  }

  return (
    <div>
      <PageHeader title="Filters" description="Saved hunt presets. Work mode and geography stay filters, not hard gates." icon="magnet" />
      <Card className="mb-4">
        <form className="grid gap-3 md:grid-cols-4" onSubmit={onSubmit}>
          <input name="name" required placeholder="Preset name" className="rounded-xl border border-border bg-card px-3 py-2 text-sm" />
          <input name="min_score" type="number" defaultValue={80} className="rounded-xl border border-border bg-card px-3 py-2 text-sm" />
          <select name="geography" className="rounded-xl border border-border bg-card px-3 py-2 text-sm" defaultValue="any">
            <option value="any">Any geography</option>
            <option value="US">United States</option>
            <option value="UK">United Kingdom</option>
            <option value="EU">Europe</option>
          </select>
          <select name="work_mode" className="rounded-xl border border-border bg-card px-3 py-2 text-sm" defaultValue="any">
            <option value="any">Any work mode</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
          </select>
          <button className={cnButton("primary")} type="submit">Save preset</button>
        </form>
      </Card>
      <div className="grid gap-3">
        {presets.map((preset) => (
          <Card key={preset.preset_id}>
            <div className="flex items-center justify-between gap-3">
              <div className="font-medium">{preset.name}</div>
              <Pill>{String(preset.filters.min_score || 80)}+</Pill>
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {Object.entries(preset.filters).map(([key, value]) => (
                <Pill key={key}>{key.replaceAll("_", " ")}: {Array.isArray(value) ? value.join(", ") : String(value)}</Pill>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

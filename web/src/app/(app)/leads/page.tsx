"use client";

import { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { DataTable } from "@/components/data-table";
import { Pill, cnButton } from "@/components/ui";
import { api, type Lead } from "@/lib/api";
import { initials } from "@/lib/utils";

type LeadDetail = Lead & {
  evidence: { claim: string; source_url: string }[];
  activities: { activity_type: string; note: string; created_at: string }[];
  drafts: { channel: string; status: string }[];
  sequence_steps?: { step_number: number; status: string }[];
  replies?: { classification: string; subject: string }[];
  enrichment?: { company_domain?: string; verifier_status?: string } | null;
  qualification_reason?: string;
};

export default function LeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [detail, setDetail] = useState<LeadDetail | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [density, setDensity] = useState<"comfortable" | "compact">("comfortable");
  const [drawerTab, setDrawerTab] = useState<"overview" | "audit">("overview");
  const [audit, setAudit] = useState<{ score: number; summary: string; missing?: string[] } | null>(null);

  async function refresh() {
    const result = await api<{ leads: Lead[] }>("/api/leads?page_size=100");
    setLeads(result.leads);
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  async function bulk(action: "suppress" | "enrich" | "drafts") {
    for (const id of selected) {
      if (action === "suppress") await api(`/api/leads/${id}/suppress`, { method: "POST", body: "{}" });
      if (action === "enrich") await api(`/api/leads/${id}/enrich`, { method: "POST", body: "{}" });
      if (action === "drafts") await api(`/api/leads/${id}/drafts`, { method: "POST", body: JSON.stringify({ channel: "email" }) });
    }
    toast.success(`Updated ${selected.length} leads`);
    await refresh();
  }

  function exportCsv() {
    const rows = [["id", "contact", "company", "stage", "qualification"], ...leads.map((lead) => [lead.id, lead.contact_name, lead.company_name, lead.stage, lead.qualification])];
    const blob = new Blob([rows.map((row) => row.join(",")).join("\n")], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "lsgtm-leads.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  const columns = useMemo<ColumnDef<Lead>[]>(
    () => [
      {
        id: "select",
        header: "Select",
        cell: ({ row }) => (
          <input
            type="checkbox"
            aria-label={`Select ${row.original.contact_name}`}
            checked={selected.includes(row.original.id)}
            onChange={(event) =>
              setSelected((current) =>
                event.target.checked ? [...current, row.original.id] : current.filter((id) => id !== row.original.id),
              )
            }
          />
        ),
      },
      {
        header: "Contact",
        accessorKey: "contact_name",
        cell: ({ row }) => (
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-teal-100 text-xs font-semibold text-teal-900 dark:bg-teal-950 dark:text-teal-100">
              {initials(row.original.contact_name)}
            </div>
            <div>
              <div className="font-medium">{row.original.contact_name}</div>
              <div className="text-xs text-[var(--muted)]">{row.original.company_name}</div>
            </div>
          </div>
        ),
      },
      { header: "Service", accessorKey: "service_interest" },
      { header: "Stage", accessorKey: "stage", cell: ({ row }) => <Pill>{row.original.stage}</Pill> },
      {
        header: "Fit",
        accessorKey: "qualification",
        cell: ({ row }) => <Pill tone={row.original.qualification === "qualified" ? "green" : "slate"}>{row.original.qualification}</Pill>,
      },
      {
        id: "open",
        header: "Open",
        cell: ({ row }) => (
          <button className={cnButton("quiet")} type="button" onClick={async () => { setAudit(null); setDrawerTab("overview"); setDetail(await api<LeadDetail>(`/api/leads/${row.original.id}`)); }}>
            Open
          </button>
        ),
      },
    ],
    [selected],
  );

  return (
    <div className={density === "compact" ? "text-sm" : ""}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Leads</h1>
        <div className="flex flex-wrap gap-2">
          <button className={cnButton("quiet")} type="button" onClick={() => setDensity(density === "compact" ? "comfortable" : "compact")}>
            {density === "compact" ? "Comfortable" : "Compact"}
          </button>
          <button className={cnButton("quiet")} type="button" onClick={exportCsv}>Export CSV</button>
          <button className={cnButton("quiet")} type="button" disabled={!selected.length} onClick={() => bulk("enrich")}>Enrich</button>
          <button className={cnButton("quiet")} type="button" disabled={!selected.length} onClick={() => bulk("drafts")}>Generate drafts</button>
          <button className={cnButton("danger")} type="button" disabled={!selected.length} onClick={() => bulk("suppress")}>Suppress</button>
        </div>
      </div>
      <DataTable columns={columns} data={leads} />
      {detail && (
        <div className="fixed inset-0 z-20 flex justify-end bg-black/30" onClick={() => setDetail(null)}>
          <aside className="h-full w-full max-w-xl overflow-y-auto bg-[var(--card)] p-6 shadow-2xl" onClick={(event) => event.stopPropagation()} aria-label="Lead detail">
            <div className="mb-3 flex gap-2">
              <button className={cnButton(drawerTab === "overview" ? "primary" : "quiet")} type="button" onClick={() => setDrawerTab("overview")}>Overview</button>
              <button className={cnButton(drawerTab === "audit" ? "primary" : "quiet")} type="button" onClick={() => setDrawerTab("audit")}>Audit</button>
            </div>
            <div className="mb-4 flex items-start justify-between">
              <div>
                <div className="text-xs uppercase text-[var(--muted)]">Lead record</div>
                <h2 className="text-xl font-semibold">{detail.contact_name}</h2>
                <p className="text-sm text-[var(--muted)]">{detail.company_name} · {detail.email || "No email"}</p>
              </div>
              <button className={cnButton("quiet")} type="button" onClick={() => setDetail(null)}>Close</button>
            </div>
            <div className="rounded-xl border border-[var(--border)] p-3 text-sm">
              <div className="font-medium">Score breakdown</div>
              <p className="mt-1 text-[var(--muted)]">Fit: {detail.qualification}. {detail.qualification_reason || "No qualification reason yet."}</p>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button
                className={cnButton("primary")}
                type="button"
                onClick={async () => {
                  await api(`/api/leads/${detail.id}/enrich`, { method: "POST", body: "{}" });
                  setDetail(await api<LeadDetail>(`/api/leads/${detail.id}`));
                  toast.success("Enrichment complete");
                }}
              >
                Run enrichment
              </button>
              <button
                className={cnButton("quiet")}
                type="button"
                onClick={async () => {
                  const result = await api<{ score: number; summary: string; missing?: string[] }>(`/api/leads/${detail.id}/audit`, { method: "POST", body: "{}" });
                  setAudit(result);
                  setDrawerTab("audit");
                  toast.success(`Audit score ${result.score}`);
                }}
              >
                Run site audit
              </button>
              <button
                className={cnButton("quiet")}
                type="button"
                onClick={async () => {
                  await api(`/api/leads/${detail.id}/linkedin`, { method: "POST", body: JSON.stringify({ profile_url: "" }) });
                  toast.success("LinkedIn task created");
                }}
              >
                Create LinkedIn task
              </button>
            </div>
            {drawerTab === "audit" && (
              <div className="mt-4 rounded-xl border border-[var(--border)] p-3 text-sm">
                <div className="font-medium">Website audit</div>
                {audit ? (
                  <>
                    <p className="mt-1">Score {audit.score}</p>
                    <p className="mt-1 text-[var(--muted)]">{audit.summary}</p>
                    <ul className="mt-2 list-disc pl-5">
                      {(audit.missing || []).map((item) => <li key={item}>{item}</li>)}
                    </ul>
                  </>
                ) : (
                  <p className="mt-1 text-[var(--muted)]">Run a free homepage audit to see missing chat, forms, SSL, and DNS items.</p>
                )}
              </div>
            )}
            <h3 className="mt-6 text-sm font-semibold">Timeline</h3>
            <ol className="mt-3 grid gap-3 border-l border-[var(--border)] pl-4 text-sm">
              {(detail.evidence || []).map((item, index) => <li key={`e-${index}`}>Signal / evidence · {item.claim}</li>)}
              {detail.enrichment && <li>Enrichment · {detail.enrichment.company_domain} · {detail.enrichment.verifier_status}</li>}
              {(detail.drafts || []).map((item, index) => <li key={`d-${index}`}>Draft · {item.channel} · {item.status}</li>)}
              {(detail.sequence_steps || []).map((item) => <li key={`s-${item.step_number}`}>Sequence step {item.step_number} · {item.status}</li>)}
              {(detail.replies || []).map((item, index) => <li key={`r-${index}`}>Reply · {item.classification} · {item.subject}</li>)}
              {(detail.activities || []).map((item, index) => <li key={`a-${index}`}>{item.activity_type} · {item.note}</li>)}
            </ol>
          </aside>
        </div>
      )}
    </div>
  );
}

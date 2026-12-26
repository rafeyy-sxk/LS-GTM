"use client";

import { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { BrandLogo, SourceChip } from "@/components/brand-assets";
import { DataTable } from "@/components/data-table";
import { PageHeader, Pill, cnButton } from "@/components/ui";
import { api, type Signal } from "@/lib/api";

export default function SignalsPage() {
  const [signals, setSignals] = useState<Signal[]>([]);

  async function refresh() {
    setSignals(await api<Signal[]>("/api/signals"));
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  const columns = useMemo<ColumnDef<Signal, unknown>[]>(
    () => [
      {
        header: "Signal",
        accessorKey: "title",
        cell: ({ row }) => (
          <div>
            <a className="font-medium hover:underline" href={row.original.source_url} target="_blank" rel="noreferrer">
              {row.original.title}
            </a>
            <div className="mt-1"><SourceChip source={row.original.source} /></div>
          </div>
        ),
      },
      {
        header: "Score",
        accessorKey: "confidence_score",
        cell: ({ row }) => (
          <div className="w-28">
            <div className="mb-1 text-xs">{row.original.confidence_score}%</div>
            <div className="h-2 rounded-full bg-slate-200 dark:bg-slate-800">
              <div className="h-2 rounded-full bg-teal-600" style={{ width: `${row.original.confidence_score}%` }} />
            </div>
          </div>
        ),
      },
      {
        header: "Status",
        accessorKey: "status",
        cell: ({ row }) => (
          <Pill tone={row.original.intent_label === "vendor" ? "red" : row.original.audit_passed ? "green" : "slate"}>
            {row.original.status}
          </Pill>
        ),
      },
      {
        header: "Action",
        cell: ({ row }) =>
          row.original.audit_passed && row.original.status !== "converted" ? (
            <button
              className={cnButton("primary")}
              type="button"
              onClick={async () => {
                try {
                  await api(`/api/signals/${row.original.id}/convert`, { method: "POST", body: "{}" });
                  toast.success("Converted to lead");
                  await refresh();
                } catch (error) {
                  toast.error(error instanceof Error ? error.message : "Convert failed");
                }
              }}
            >
              Convert to lead
            </button>
          ) : (
            <span className="text-muted-foreground">—</span>
          ),
      },
    ],
    [],
  );

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <PageHeader title="Signals" description="Public buying signals with the source that published them." icon="radar" />
        <div className="flex flex-wrap gap-2 text-sm">
          {["hackernews", "reddit", "upwork", "csv"].map((source) => (
            <a key={source} className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1 capitalize" href={`/sources/${source}`}>
              <BrandLogo source={source} size={14} />
              {source}
            </a>
          ))}
        </div>
      </div>
      <DataTable columns={columns} data={signals} />
    </div>
  );
}

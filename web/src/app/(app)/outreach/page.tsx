"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BrandLogo, EmptyState } from "@/components/brand-assets";
import { Card, PageHeader, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type QueueItem = {
  id: number;
  to_email: string;
  subject: string;
  body: string;
  status: string;
  blocked_reason?: string;
  send_approved?: number | boolean;
};

export default function OutreachPage() {
  const [items, setItems] = useState<QueueItem[]>([]);

  async function refresh() {
    setItems(await api<QueueItem[]>("/api/outbox"));
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  return (
    <div>
      <PageHeader title="Outreach queue" description="Each message needs send approval while outreach is in draft-only mode." icon="send" />
      <div className="grid gap-3">
        {items.length === 0 && <EmptyState icon="mail" title="No queued messages" detail="Approve a draft to create the first sequence step." />}
        {items.map((item) => (
          <Card key={item.id}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-2">
                <BrandLogo source="gmail" size={22} />
                <div>
                  <div className="font-medium">{item.to_email}</div>
                  <div className="text-sm text-muted-foreground">{item.subject}</div>
                </div>
              </div>
              <Pill tone={item.status === "sent" ? "green" : "amber"}>{item.status}</Pill>
            </div>
            <p className="mt-3 whitespace-pre-wrap text-sm">{item.body}</p>
            {item.blocked_reason && <p className="mt-2 text-xs text-muted-foreground">Hold: {item.blocked_reason}</p>}
            {(item.status === "queued" || item.status === "blocked") && (
              <button
                className={`${cnButton("primary")} mt-3`}
                type="button"
                onClick={async () => {
                  await api(`/api/outbox/${item.id}/send`, { method: "POST", body: "{}" });
                  toast.success("Send approval recorded");
                  await refresh();
                }}
              >
                Approve and send
              </button>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}

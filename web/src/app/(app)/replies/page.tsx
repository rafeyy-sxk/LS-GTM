"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BrandLogo, EmptyState } from "@/components/brand-assets";
import { Card, PageHeader, Pill, cnButton } from "@/components/ui";
import { api } from "@/lib/api";

type Reply = { id: number; sender_email: string; classification: string; subject: string; body: string; action_taken: string };

export default function RepliesPage() {
  const [replies, setReplies] = useState<Reply[]>([]);

  async function refresh() {
    setReplies(await api<Reply[]>("/api/replies"));
  }

  useEffect(() => {
    refresh().catch((error: Error) => toast.error(error.message));
  }, []);

  return (
    <div>
      <PageHeader
        title="Replies"
        description="Inbox replies stay classified locally. Nothing is sent from this page."
        icon="chat-bubble"
        actions={<button
          className={cnButton("quiet")}
          type="button"
          onClick={async () => {
            const result = await api<{ ingested: number }>("/api/inbox/poll", { method: "POST", body: "{}" });
            toast.success(`Ingested ${result.ingested} replies`);
            await refresh();
          }}
        >
          Poll inbox
        </button>}
      />
      <div className="mb-4 flex items-center gap-2 text-sm"><BrandLogo source="gmail" size={22} /> Gmail</div>
      <div className="grid gap-3">
        {replies.length === 0 && <EmptyState icon="chat-bubble" title="No replies ingested yet" />}
        {replies.map((reply) => (
          <Card key={reply.id}>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <BrandLogo source="gmail" size={18} />
                <div className="font-medium">{reply.sender_email}</div>
              </div>
              <Pill>{reply.classification}</Pill>
            </div>
            <div className="text-sm text-muted-foreground">{reply.subject}</div>
            <p className="mt-2 text-sm">{reply.body}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}

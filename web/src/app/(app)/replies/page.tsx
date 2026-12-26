"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Card, Pill, cnButton } from "@/components/ui";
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
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Replies</h1>
        <button
          className={cnButton("quiet")}
          type="button"
          onClick={async () => {
            const result = await api<{ ingested: number }>("/api/inbox/poll", { method: "POST", body: "{}" });
            toast.success(`Ingested ${result.ingested} replies`);
            await refresh();
          }}
        >
          Poll inbox
        </button>
      </div>
      <div className="grid gap-3">
        {replies.length === 0 && <Card>No replies ingested yet.</Card>}
        {replies.map((reply) => (
          <Card key={reply.id}>
            <div className="flex items-center justify-between">
              <div className="font-medium">{reply.sender_email}</div>
              <Pill>{reply.classification}</Pill>
            </div>
            <div className="text-sm text-[var(--muted)]">{reply.subject}</div>
            <p className="mt-2 text-sm">{reply.body}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}

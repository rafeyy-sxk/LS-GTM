"use client";

import { useEffect, useState } from "react";
import { Card, Pill } from "@/components/ui";
import { api } from "@/lib/api";

type Channel = { id: string; label: string; status: string; protocol?: string };

export default function ChannelsPage() {
  const [channels, setChannels] = useState<Channel[]>([]);
  useEffect(() => {
    api<Channel[]>("/api/integrations").then(setChannels).catch(() => setChannels([]));
  }, []);
  return (
    <div>
      <h1 className="mb-4 text-2xl font-semibold">Channels</h1>
      <div className="grid gap-3 md:grid-cols-3">
        {channels.map((channel) => (
          <Card key={channel.id}>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">{channel.label}</h2>
              <Pill>{channel.status}</Pill>
            </div>
            <p className="mt-2 text-sm text-muted-foreground">{channel.protocol || "Official API only"}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}

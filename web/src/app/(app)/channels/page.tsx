"use client";

import { useEffect, useState } from "react";
import { BrandLogo } from "@/components/brand-assets";
import { Card, PageHeader, Pill } from "@/components/ui";
import { api } from "@/lib/api";

type Channel = { id: string; label: string; status: string; protocol?: string };

export default function ChannelsPage() {
  const [channels, setChannels] = useState<Channel[]>([]);
  useEffect(() => {
    api<Channel[]>("/api/integrations").then(setChannels).catch(() => setChannels([]));
  }, []);
  return (
    <div>
      <PageHeader title="Channels" description="Official APIs and manual outreach channels. Logos identify the platform only." icon="link" />
      <div className="grid gap-3 md:grid-cols-3">
        {[
          { id: "gmail", label: "Gmail", status: "draft approval", protocol: "Owner-approved email only" },
          { id: "twilio", label: "Twilio calls", status: "manual", protocol: "Call list from public numbers" },
          ...channels,
        ].map((channel) => (
          <Card key={channel.id} className="group">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <BrandLogo source={channel.id} size={28} />
                <h2 className="font-semibold">{channel.label}</h2>
              </div>
              <Pill>{channel.status}</Pill>
            </div>
            <p className="mt-2 text-sm text-muted-foreground">{channel.protocol || "Official API only"}</p>
          </Card>
        ))}
      </div>
    </div>
  );
}

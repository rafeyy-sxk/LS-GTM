"use client";

import { useEffect, useState } from "react";
import { Card, Pill } from "@/components/ui";
import { api } from "@/lib/api";

type Motion = { motion_id: string; name: string; signal_type: string; steps: string[] };

export default function MotionsPage() {
  const [motions, setMotions] = useState<Motion[]>([]);
  useEffect(() => {
    api<Motion[]>("/api/motions").then(setMotions).catch(() => setMotions([]));
  }, []);
  return (
    <div>
      <h1 className="page-title">Motions</h1>
      <p className="mt-2 text-sm text-muted-foreground">Approval-only playbooks. Nothing sends until you approve each step.</p>
      <div className="mt-4 grid gap-3">
        {motions.map((motion) => (
          <Card key={motion.motion_id} className="hover-lift">
            <div className="flex items-center justify-between gap-3">
              <div className="font-medium">{motion.name}</div>
              <Pill>{motion.signal_type}</Pill>
            </div>
            <ol className="mt-3 grid gap-2 text-sm">
              {motion.steps.map((step, index) => <li key={step}>{index + 1}. {step}</li>)}
            </ol>
          </Card>
        ))}
      </div>
    </div>
  );
}

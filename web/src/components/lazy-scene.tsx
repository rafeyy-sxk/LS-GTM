"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { canUse3d } from "@/lib/prefs";

const Scene3D = dynamic(() => import("@/components/scene-3d"), { ssr: false });

export function LazyScene({ points }: { points?: number }) {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => setEnabled(canUse3d()), []);
  if (!enabled) {
    return (
      <div className="flex h-64 items-center justify-center rounded-2xl border border-[var(--border)] bg-[var(--card)] text-sm text-[var(--muted)]">
        3D view is paused for reduced motion or low-power devices.
      </div>
    );
  }
  return <Scene3D points={points} />;
}

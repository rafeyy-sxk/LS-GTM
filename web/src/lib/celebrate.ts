"use client";

import confetti from "canvas-confetti";
import { prefersReducedMotion } from "@/lib/prefs";

export function celebrate() {
  if (typeof window === "undefined" || prefersReducedMotion()) return;
  confetti({ particleCount: 90, spread: 70, origin: { y: 0.7 }, colors: ["#f472b6", "#fb923c", "#a78bfa", "#22d3ee", "#34d399"] });
}

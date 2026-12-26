"use client";

export function prefersReducedMotion() {
  if (typeof window === "undefined") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function lowPowerDevice() {
  if (typeof navigator === "undefined") return true;
  const cores = navigator.hardwareConcurrency || 4;
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory || 4;
  return cores <= 4 || memory <= 4;
}

export function canUse3d() {
  return !prefersReducedMotion() && !lowPowerDevice();
}

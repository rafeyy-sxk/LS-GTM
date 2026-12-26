"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { prefersReducedMotion } from "@/lib/prefs";

const LoginScene = dynamic(() => import("@/components/login-scene"), { ssr: false });

function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl") || canvas.getContext("experimental-webgl"));
  } catch {
    return false;
  }
}

export function LoginHero() {
  const [mode, setMode] = useState<"pending" | "webgl" | "fallback">("pending");
  useEffect(() => {
    setMode(!prefersReducedMotion() && webglAvailable() ? "webgl" : "fallback");
  }, []);

  if (mode !== "webgl") {
    return (
      <div className="login-fallback absolute inset-0" aria-hidden="true">
        <div className="login-aurora" />
        <div className="login-grid" />
        <div className="login-poster" />
      </div>
    );
  }

  return (
    <div className="absolute inset-0">
      <LoginScene />
    </div>
  );
}

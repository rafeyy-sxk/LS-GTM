"use client";

import { FormEvent, useEffect, useState } from "react";
import { createClient } from "@supabase/supabase-js";
import { Eye, EyeOff, Moon, Sun } from "lucide-react";
import { motion } from "framer-motion";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import { MeshGradient } from "@/components/mesh-gradient";
import { LoginHero } from "@/components/login-hero";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const CHIPS = ["Proof on every claim", "80+ win score only", "Zero-AI core", "Demand Radar"];
const SAMPLE_SIGNALS = [
  "Sample · n8n workflow failed without an error",
  "Sample · Twilio call drops after the greeting",
  "Sample · Need someone who knows LangGraph",
  "Sample · Voice latency above the support SLA",
];

export default function LoginPage() {
  const { theme, setTheme } = useTheme();
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(true);
  const [email, setEmail] = useState("");

  useEffect(() => {
    const saved = localStorage.getItem("lsgtm.rememberEmail");
    if (saved) setEmail(saved);
  }, []);

  function client() {
    const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
    const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
    if (!url || !key) return null;
    return createClient(url, key);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const nextEmail = String(form.get("email") || "");
    const password = String(form.get("password") || "");
    const supabase = client();
    setLoading(true);
    setMessage("");
    try {
      if (remember) localStorage.setItem("lsgtm.rememberEmail", nextEmail);
      else localStorage.removeItem("lsgtm.rememberEmail");
      if (!supabase) {
        sessionStorage.setItem("lsgtm.localEmail", nextEmail);
        window.location.href = "/overview";
        return;
      }
      const { data, error } = await supabase.auth.signInWithPassword({ email: nextEmail, password });
      if (error || !data.session) throw new Error(error?.message || "Sign-in failed");
      sessionStorage.setItem("lsgtm.idToken", data.session.access_token);
      window.location.href = "/overview";
    } catch (error) {
      const text = error instanceof Error ? error.message : "Sign-in failed";
      setMessage(text);
      toast.error(text);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative min-h-screen overflow-x-hidden">
      <MeshGradient className="absolute inset-0" />
      <div className="pointer-events-none absolute inset-y-0 right-0 hidden w-[42%] opacity-70 lg:block">
        <LoginHero />
      </div>
      <header className="relative z-10 flex items-center justify-between px-5 py-5 md:px-10">
        <div className="flex items-center gap-3">
          <div className="logo-mark">LG</div>
          <div className="font-display text-xl text-white drop-shadow">LS-GTM</div>
        </div>
        <Button variant="outline" size="icon" aria-label="Toggle dark mode" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
        </Button>
      </header>
      <main className="relative z-10 mx-auto grid min-h-[calc(100vh-88px)] w-full max-w-6xl items-center gap-10 overflow-x-hidden px-5 pb-10 lg:grid-cols-[1.15fr_0.85fr] lg:px-10">
        <motion.section className="min-w-0" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ type: "spring", stiffness: 120, damping: 16 }}>
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-white/80">Buyer intelligence</p>
          <h1 className="login-title mt-4 max-w-full text-white drop-shadow-lg">Find clients who already need you.</h1>
          <p className="mt-4 max-w-lg text-base text-white md:text-lg">Evidence-backed buyer signals, core-issue dossiers, and proof-first outreach.</p>
          <div className="mt-6 flex flex-wrap gap-2">
            {CHIPS.map((chip) => (
              <span key={chip} className="rounded-full border border-white/30 bg-white/15 px-3 py-1 text-xs text-white backdrop-blur">{chip}</span>
            ))}
          </div>
          <div className="mt-8 overflow-hidden rounded-2xl border border-white/20 bg-black/20 py-3 text-white backdrop-blur">
            <div className="px-4 text-[11px] uppercase tracking-[0.18em] text-white/70">Sample signal ticker</div>
            <div className="mt-2 overflow-hidden">
              <div className="marquee px-4 text-sm">
                {[...SAMPLE_SIGNALS, ...SAMPLE_SIGNALS].map((item, index) => <span key={`${item}-${index}`}>{item}</span>)}
              </div>
            </div>
          </div>
        </motion.section>
        <motion.form
          onSubmit={onSubmit}
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="border-beam w-full rounded-[28px] border border-white/30 bg-white/90 p-6 shadow-2xl backdrop-blur-xl dark:bg-slate-950/80 md:p-8"
        >
          <h2 className="font-display text-3xl">Sign in</h2>
          <p className="mt-2 text-sm text-muted-foreground">Owner account only. Public sign-up is disabled.</p>
          <div className="mt-6 grid gap-2">
            <Label htmlFor="email">Work email</Label>
            <Input id="email" name="email" type="email" required autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} />
          </div>
          <div className="mt-4 grid gap-2">
            <Label htmlFor="password">Password</Label>
            <div className="relative">
              <Input id="password" name="password" type={showPassword ? "text" : "password"} required autoComplete="current-password" />
              <button type="button" className="absolute right-2 top-1.5" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((value) => !value)}>
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>
          <label className="mt-4 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={remember} onChange={(event) => setRemember(event.target.checked)} />
            Remember me
          </label>
          <button className="shimmer-btn mt-6 h-11 w-full rounded-xl text-base font-semibold text-white" type="submit" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
          {message && <p className="mt-3 text-sm text-rose-600" role="alert">{message}</p>}
        </motion.form>
      </main>
    </div>
  );
}

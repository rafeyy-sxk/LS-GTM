"use client";

import { FormEvent, useState } from "react";
import { createClient } from "@supabase/supabase-js";
import { Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { LazyScene } from "@/components/lazy-scene";
import { cnButton } from "@/components/ui";

export default function LoginPage() {
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  function client() {
    const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
    const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
    if (!url || !key) return null;
    return createClient(url, key);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") || "");
    const password = String(form.get("password") || "");
    const supabase = client();
    setLoading(true);
    setMessage("");
    try {
      if (!supabase) {
        sessionStorage.setItem("lsgtm.localEmail", email);
        window.location.href = "/overview";
        return;
      }
      const { data, error } = await supabase.auth.signInWithPassword({ email, password });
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

  async function resetPassword() {
    const email = (document.querySelector('input[name="email"]') as HTMLInputElement | null)?.value;
    const supabase = client();
    if (!email || !supabase) {
      toast.error("Enter your email first.");
      return;
    }
    const { error } = await supabase.auth.resetPasswordForEmail(email);
    if (error) toast.error(error.message);
    else toast.success("Password reset email sent.");
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <section className="relative hidden overflow-hidden bg-[#071018] p-10 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="text-lg font-semibold">LS-GTM</div>
        <div className="relative z-10">
          <h1 className="max-w-md text-4xl font-semibold tracking-tight">A quieter way to find real buyers.</h1>
          <p className="mt-4 max-w-md text-slate-300">Signals, enrichment, and approval-gated outreach for Voice AI and SMS AI.</p>
          <div className="mt-8">
            <LazyScene points={24} />
          </div>
        </div>
        <div className="text-sm text-slate-400">Owner account only. Public sign-up is disabled.</div>
      </section>
      <section className="flex items-center justify-center bg-[var(--background)] p-6">
        <form onSubmit={onSubmit} className="w-full max-w-md rounded-3xl border border-white/20 bg-white/70 p-8 shadow-2xl backdrop-blur-xl dark:bg-slate-950/60">
          <h2 className="text-2xl font-semibold">Sign in to your workspace</h2>
          <p className="mt-2 text-sm text-[var(--muted)]">Use the owner email and password. There is no public sign-up.</p>
          <label className="mt-6 block text-sm">
            Work email
            <input name="email" type="email" required autoComplete="username" className="mt-1 w-full rounded-xl border border-[var(--border)] bg-transparent px-3 py-2" />
          </label>
          <label className="mt-4 block text-sm">
            Password
            <div className="relative mt-1">
              <input name="password" type={showPassword ? "text" : "password"} required autoComplete="current-password" className="w-full rounded-xl border border-[var(--border)] bg-transparent px-3 py-2 pr-10" />
              <button type="button" className="absolute right-2 top-2 p-1" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((value) => !value)}>
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>
          <button className={`${cnButton("primary")} mt-6 w-full`} type="submit" disabled={loading}>
            {loading ? "Signing in…" : "Sign in"}
          </button>
          <button className="mt-3 text-sm text-teal-700 underline dark:text-teal-300" type="button" onClick={resetPassword}>
            Forgot password
          </button>
          {message && <p className="mt-3 text-sm text-red-600" role="alert">{message}</p>}
        </form>
      </section>
    </div>
  );
}

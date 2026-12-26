"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { createClient } from "@supabase/supabase-js";
import { Eye, EyeOff, Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { safeNextPath, writeSessionCookie } from "@/lib/session";

function LoginForm() {
  const { theme, setTheme } = useTheme();
  const searchParams = useSearchParams();
  const nextPath = safeNextPath(searchParams.get("next"));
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
        writeSessionCookie("local");
        window.location.href = nextPath;
        return;
      }
      const { data, error } = await supabase.auth.signInWithPassword({ email: nextEmail, password });
      if (error || !data.session) throw new Error(error?.message || "Sign-in failed");
      sessionStorage.setItem("lsgtm.idToken", data.session.access_token);
      writeSessionCookie(data.session.access_token, data.session.expires_in);
      window.location.href = nextPath;
    } catch (error) {
      const text = error instanceof Error ? error.message : "Sign-in failed";
      setMessage(text);
      toast.error(text);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative min-h-screen overflow-x-hidden text-[#0B1026]">
      <picture>
        <source srcSet="/brand/login-bg.webp" type="image/webp" />
        <img src="/brand/login-bg.jpg" alt="" className="absolute inset-0 h-full w-full object-cover" />
      </picture>
      <div className="absolute inset-0 hidden bg-[#0B1026]/70 dark:block" />
      <header className="relative z-10 flex items-center justify-between px-5 py-5 md:px-10">
        <div className="flex items-center gap-3">
          <img src="/brand/lsgtm-icon-192.png" alt="" width={40} height={40} className="h-10 w-10 rounded-[12px] object-cover" />
          <div className="brand-name text-lg text-[#0B1026] dark:text-white">LS GTM</div>
        </div>
        <Button variant="outline" size="icon" aria-label="Toggle dark mode" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
        </Button>
      </header>
      <main className="relative z-10 mx-auto grid min-h-[calc(100vh-88px)] w-full max-w-6xl items-center gap-10 px-5 pb-10 lg:grid-cols-[1.15fr_0.85fr] lg:px-10">
        <section className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-zinc-500 dark:text-zinc-300">Buyer intelligence</p>
          <h1 className="login-title mt-4 max-w-xl text-[#0B1026] dark:text-white">Find clients who already need you.</h1>
        </section>
        <form
          onSubmit={onSubmit}
          className="w-full rounded-xl border border-zinc-200 bg-white p-6 shadow-sm md:p-8"
        >
          <h2 className="text-2xl font-semibold tracking-normal">Sign in</h2>
          <p className="mt-2 text-sm text-zinc-500">Owner account only. Public sign-up is disabled.</p>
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
          <button className="mt-6 h-11 w-full rounded-xl bg-[#7C5CFF] text-base font-semibold text-white" type="submit" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
          {message && <p className="mt-3 text-sm text-rose-600" role="alert">{message}</p>}
        </form>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}

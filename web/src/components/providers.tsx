"use client";

import { ThemeProvider } from "next-themes";
import { useEffect } from "react";
import { createClient } from "@supabase/supabase-js";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";

function SessionBridge() {
  useEffect(() => {
    const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
    const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
    if (!url || !key) return;
    const supabase = createClient(url, key);
    supabase.auth.getSession().then(({ data }) => {
      if (data.session?.access_token) sessionStorage.setItem("lsgtm.idToken", data.session.access_token);
    });
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.access_token) sessionStorage.setItem("lsgtm.idToken", session.access_token);
      else sessionStorage.removeItem("lsgtm.idToken");
    });
    return () => data.subscription.unsubscribe();
  }, []);
  return null;
}

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem>
      <TooltipProvider>
        <SessionBridge />
        {children}
        <Toaster richColors position="top-right" />
      </TooltipProvider>
    </ThemeProvider>
  );
}

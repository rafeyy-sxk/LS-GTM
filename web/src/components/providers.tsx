"use client";

import { ThemeProvider } from "next-themes";
import { useEffect } from "react";
import { createClient } from "@supabase/supabase-js";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { clearSessionCookie, writeSessionCookie } from "@/lib/session";

function SessionBridge() {
  useEffect(() => {
    const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
    const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
    if (!url || !key) return;
    const supabase = createClient(url, key);
    supabase.auth.getSession().then(({ data }) => {
      if (data.session?.access_token) {
        sessionStorage.setItem("lsgtm.idToken", data.session.access_token);
        writeSessionCookie(data.session.access_token, data.session.expires_in);
      }
    });
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.access_token) {
        sessionStorage.setItem("lsgtm.idToken", session.access_token);
        writeSessionCookie(session.access_token, session.expires_in);
      } else {
        sessionStorage.removeItem("lsgtm.idToken");
        clearSessionCookie();
      }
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

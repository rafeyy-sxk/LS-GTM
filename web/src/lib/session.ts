export const SESSION_COOKIE = "lsgtm.session";

export function hostedAuthEnabled() {
  return Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY);
}

export function safeNextPath(value: string | null | undefined) {
  if (!value) return "/overview";
  if (!value.startsWith("/") || value.startsWith("//") || value.startsWith("/login")) return "/overview";
  return value;
}

function decodeJwtPayload(token: string): { exp?: number; sub?: string } | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const normalized = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
    const json = typeof atob === "function" ? atob(padded) : Buffer.from(padded, "base64").toString("utf8");
    const payload = JSON.parse(json) as { exp?: number; sub?: string };
    return payload && typeof payload === "object" ? payload : null;
  } catch {
    return null;
  }
}

export function isSessionTokenValid(token: string | undefined | null) {
  if (!token) return false;
  if (!hostedAuthEnabled()) return token === "local" || token.startsWith("local:");
  const payload = decodeJwtPayload(token);
  if (!payload?.sub) return false;
  if (typeof payload.exp === "number" && payload.exp * 1000 <= Date.now()) return false;
  return true;
}

export function writeSessionCookie(token: string, maxAgeSeconds?: number) {
  if (typeof document === "undefined") return;
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  const maxAge = maxAgeSeconds && maxAgeSeconds > 0 ? `; Max-Age=${Math.floor(maxAgeSeconds)}` : "";
  document.cookie = `${SESSION_COOKIE}=${encodeURIComponent(token)}; Path=/; SameSite=Lax${secure}${maxAge}`;
}

export function clearSessionCookie() {
  if (typeof document === "undefined") return;
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${SESSION_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax${secure}`;
}

export function readSessionCookie() {
  if (typeof document === "undefined") return "";
  const prefix = `${SESSION_COOKIE}=`;
  const match = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : "";
}

export async function signOutSession() {
  clearSessionCookie();
  sessionStorage.removeItem("lsgtm.idToken");
  sessionStorage.removeItem("lsgtm.localEmail");
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (url && key) {
    const { createClient } = await import("@supabase/supabase-js");
    await createClient(url, key).auth.signOut();
  }
}

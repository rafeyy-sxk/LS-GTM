export type Summary = {
  lead_count: number;
  company_count: number;
  pending_drafts: number;
  suppressed_count: number;
  stage_counts: Record<string, number>;
  status_badge?: string;
  ai?: { available: boolean; label: string; note: string };
  controls?: {
    outreach_mode: string;
    discovery_enabled: boolean;
    sends_per_inbox_min: number;
    sends_per_inbox_max: number;
    reaudit_cooldown_days: number;
    pause_reason?: string;
  };
};

export type Signal = {
  id: number;
  source: string;
  title: string;
  source_url: string;
  confidence_score: number;
  audit_passed: boolean;
  intent_label?: string;
  status: string;
  budget_signal?: string;
  gap_summary?: string;
  converted_lead_id?: number | null;
};

export type Lead = {
  id: number;
  contact_name: string;
  company_name: string;
  service_interest: string;
  stage: string;
  qualification: string;
  email?: string;
};

function authHeaders(): HeadersInit {
  if (typeof window === "undefined") return {};
  const token = sessionStorage.getItem("lsgtm.idToken");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

let csrfToken = "";

async function ensureCsrf() {
  if (typeof window === "undefined" || csrfToken) return csrfToken;
  try {
    const response = await fetch("/api/csrf", { headers: { Accept: "application/json" } });
    if (!response.ok) return "";
    const payload = (await response.json()) as { csrf?: string };
    csrfToken = payload.csrf || "";
  } catch {
    csrfToken = "";
  }
  return csrfToken;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  const auth = authHeaders();
  if ("Authorization" in auth) headers.set("Authorization", String(auth.Authorization));
  if (options.body) headers.set("Content-Type", "application/json");
  if (options.method && options.method !== "GET") {
    const csrf = (await ensureCsrf()) || document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
    if (csrf) headers.set("X-LSGTM-CSRF", csrf);
  }
  const response = await fetch(path, { ...options, headers });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
  return payload as T;
}

const LOGO_ALIASES: Record<string, string> = {
  linkedin: "linkedin",
  gmail: "gmail",
  email: "gmail",
  mail: "gmail",
  google: "google",
  "google-news": "google",
  meet: "google-meet",
  "google-meet": "google-meet",
  calendar: "google-calendar",
  "google-calendar": "google-calendar",
  upwork: "upwork",
  "intent:upwork": "upwork",
  twilio: "twilio",
  call: "twilio",
  calls: "twilio",
  phone: "twilio",
  reddit: "reddit",
  "intent:reddit": "reddit",
  hackernews: "hacker-news",
  hn: "hacker-news",
  "hn-ask": "hacker-news",
  "intent:hn_hiring": "hacker-news",
  github: "github",
  "github-issues": "github",
  "discourse-supabase": "supabase",
  "discourse-vercel": "vercel",
  stackoverflow: "stack-overflow",
  "stack-overflow": "stack-overflow",
  devto: "devto",
  "dev.to": "devto",
  bluesky: "bluesky",
  mastodon: "mastodon",
  producthunt: "product-hunt",
  "product-hunt": "product-hunt",
  x: "x",
  twitter: "x",
  slack: "slack",
  discord: "discord",
  whatsapp: "whatsapp",
  telegram: "telegram",
  zoom: "zoom",
  calendly: "calendly",
  indeed: "indeed",
  wellfound: "wellfound",
  crunchbase: "crunchbase",
  clutch: "clutch",
  fiverr: "fiverr",
  vercel: "vercel",
  supabase: "supabase",
  hubspot: "hubspot",
  gohighlevel: "gohighlevel",
};

export function logoKey(source?: string | null) {
  if (!source) return "";
  const raw = source.trim().toLowerCase().replace(/^community:/, "").replace(/^intent:/, "");
  if (LOGO_ALIASES[source.trim().toLowerCase()]) return LOGO_ALIASES[source.trim().toLowerCase()];
  if (LOGO_ALIASES[raw]) return LOGO_ALIASES[raw];
  if (raw.includes("linkedin")) return "linkedin";
  if (raw.includes("upwork")) return "upwork";
  if (raw.includes("reddit")) return "reddit";
  if (raw.includes("github")) return "github";
  if (raw.includes("hacker") || raw === "hn" || raw.includes("hn-")) return "hacker-news";
  if (raw.includes("gmail") || raw.includes("email")) return "gmail";
  if (raw.includes("twilio") || raw.includes("call")) return "twilio";
  return "";
}

export function sourceFromUrl(url?: string | null) {
  if (!url) return "";
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    if (host.includes("linkedin")) return "linkedin";
    if (host.includes("upwork")) return "upwork";
    if (host.includes("reddit")) return "reddit";
    if (host.includes("github")) return "github";
    if (host.includes("ycombinator") || host.includes("news.ycombinator")) return "hacker-news";
    if (host.includes("stackoverflow")) return "stack-overflow";
    if (host.includes("dev.to")) return "devto";
    if (host.includes("producthunt")) return "product-hunt";
    if (host.includes("remoteok")) return "remoteok";
    return host;
  } catch {
    return "";
  }
}

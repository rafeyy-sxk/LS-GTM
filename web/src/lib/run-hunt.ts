import { api } from "@/lib/api";

type HuntStatus = { run?: { status?: string } | null };

export async function runHuntNow() {
  await api("/api/hunt/start", { method: "POST", body: JSON.stringify({ live: true }) });
  let status = await api<HuntStatus>("/api/hunt");
  while (status.run?.status === "running") {
    status = await api<HuntStatus>("/api/hunt/step", { method: "POST", body: "{}" });
  }
}

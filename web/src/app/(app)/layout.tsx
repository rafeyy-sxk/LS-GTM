import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { Shell } from "@/components/shell";
import { SESSION_COOKIE, isSessionTokenValid, safeNextPath } from "@/lib/session";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!isSessionTokenValid(token)) {
    const headerList = await headers();
    const nextPath = safeNextPath(headerList.get("x-lsgtm-path") || "/overview");
    redirect(`/login?next=${encodeURIComponent(nextPath)}`);
  }
  return <Shell>{children}</Shell>;
}

import type { NextConfig } from "next";

const apiOrigin = process.env.LSGTM_API_ORIGIN || "http://127.0.0.1:8766";

const nextConfig: NextConfig = {
  async rewrites() {
    if (process.env.VERCEL) return [];
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;

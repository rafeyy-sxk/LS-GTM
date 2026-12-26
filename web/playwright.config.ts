import { defineConfig } from "@playwright/test";

const db = process.env.LSGTM_E2E_DATABASE_URL || "/tmp/lsgtm-e2e.sqlite3";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  use: {
    baseURL: "http://127.0.0.1:3003",
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: `PYTHONPATH=../src LSGTM_SEED_DEMO=1 LSGTM_HUNT_LIVE=0 LSGTM_DISABLE_LLM_AUDIT=1 python3 -m lsgtm --db ${db} serve --port 8766 --seed-demo`,
      url: "http://127.0.0.1:8766/api/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run build && npm run start -- --port 3003",
      url: "http://127.0.0.1:3003/login",
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
    },
  ],
});

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  use: {
    baseURL: "http://127.0.0.1:3002",
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: "PYTHONPATH=../src LSGTM_SEED_DEMO=1 LSGTM_DISABLE_LLM_AUDIT=1 python3 -m lsgtm --db /tmp/lsgtm-e2e.sqlite3 serve --port 8766 --seed-demo",
      url: "http://127.0.0.1:8766/api/health",
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: "npm run start -- --port 3002",
      url: "http://127.0.0.1:3002/login",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});

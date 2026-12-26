import { expect, test } from "@playwright/test";

test("owner can run the main dashboard flows", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/overview");
  await expect(page).toHaveURL(/\/login\?next=/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto("/login");
  await page.locator('input[name="email"]').fill("owner@example.com");
  await page.locator('input[name="password"]').fill("local-dev-only");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("AI: off, using rules & templates")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run hunt now", exact: true }).first()).toBeVisible();

  await page.goto("/signals");
  await expect(page.getByRole("heading", { name: "Signals" })).toBeVisible();

  await page.goto("/qualified");
  await expect(page.getByRole("heading", { name: "Qualified leads" })).toBeVisible();
  await page.goto("/demand");
  await expect(page.getByRole("heading", { name: "Demand Radar" })).toBeVisible();
  await page.goto("/communities");
  await expect(page.getByRole("heading", { name: "Communities" })).toBeVisible();

  await page.goto("/pipeline");
  await expect(page.getByRole("heading", { name: "Pipeline board" })).toBeVisible();
});

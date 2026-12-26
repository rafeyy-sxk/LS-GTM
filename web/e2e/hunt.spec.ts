import { expect, test } from "@playwright/test";

test("owner can start a hunt and land on qualified leads", async ({ page }) => {
  await page.goto("/login");
  await page.locator('input[name="email"]').fill("owner@example.com");
  await page.locator('input[name="password"]').fill("local-dev-only");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("Start hunting")).toBeVisible();
  await page.getByRole("button", { name: "Run hunt now" }).click();
  await expect(page.getByRole("heading", { name: "Qualified leads" })).toBeVisible({ timeout: 45_000 });
});

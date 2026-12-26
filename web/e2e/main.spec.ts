import { expect, test } from "@playwright/test";

test("owner can run the main dashboard flows", async ({ page }) => {
  await page.goto("/login");
  await page.locator('input[name="email"]').fill("owner@example.com");
  await page.locator('input[name="password"]').fill("local-dev-only");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("AI: off, using rules & templates")).toBeVisible();

  await page.goto("/signals");
  await expect(page.getByRole("heading", { name: "Signals" })).toBeVisible();
  const convert = page.getByRole("button", { name: "Convert to lead" }).first();
  if (await convert.count()) {
    await convert.click();
  }

  await page.goto("/leads");
  await page.locator("tbody").getByRole("button", { name: "Open" }).first().click();
  await expect(page.getByLabel("Lead detail")).toBeVisible();
  await page.getByRole("button", { name: "Run enrichment" }).click();
  await page.getByRole("button", { name: "Close" }).click();

  await page.goto("/outreach");
  await expect(page.getByRole("heading", { name: "Outreach queue" })).toBeVisible();
  const send = page.getByRole("button", { name: "Approve and send" }).first();
  if (await send.count()) {
    await send.click();
  }

  await page.goto("/replies");
  await page.getByRole("button", { name: "Poll inbox" }).click();

  await page.goto("/pipeline");
  await expect(page.getByRole("heading", { name: "Pipeline board" })).toBeVisible();
  const card = page.locator("[aria-roledescription='draggable'], .cursor-grab").first();
  const target = page.getByText("researching", { exact: true }).first();
  if (await card.count()) {
    await card.dragTo(target);
  }
});

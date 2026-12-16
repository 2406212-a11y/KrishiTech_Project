import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const origin = "http://localhost:3000";

test("mandi page shows Pune (Pimpri) Onion latest price and 1,680 historical observations", async ({
  page,
}) => {
  const tag = randomUUID().slice(0, 8);
  const res = await page.request.post(`${origin}/api/v1/auth/register/farmer`, {
    data: {
      full_name: `Mandi Farmer ${tag}`,
      phone: `9${Math.floor(100000000 + Math.random() * 900000000)}`,
      password: "Mandi-Check-2027",
    },
    headers: { Origin: origin },
  });
  expect(res.ok()).toBeTruthy();

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Pune (Pimpri)");
  await page.getByLabel("Market").selectOption({ label: "Pune (Pimpri)" });
  const seriesPromise = page.waitForResponse(
    (resp) => resp.url().includes("/api/v1/prices/series") && resp.status() === 200,
  );
  await page.getByLabel("Commodity").selectOption({ label: "Onion" });
  const seriesResp = await seriesPromise;
  const seriesJson = (await seriesResp.json()) as Array<{ reported_date: string; modal_price: string }>;
  expect(seriesJson).toHaveLength(1680);

  await expect(page.getByText("1680 historical observations")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("₹3,500/quintal").first()).toBeVisible();
  await expect(page.getByText(/1 December 2026/).first()).toBeVisible();
});

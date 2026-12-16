import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const origin = "http://localhost:3000";

async function registerFarmer(page: Page) {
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
}

test("mandi page shows Pune (Pimpri) Onion latest price, 1,680 historical observations, and stale forecast banner", async ({
  page,
}) => {
  await registerFarmer(page);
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
  await expect(
    page.getByText("Forecast unavailable — latest report is more than seven days old"),
  ).toBeVisible();
});

test("mandi page displays all seven eligible horizons when reports are fresh", async ({ page }) => {
  test.setTimeout(60000);
  await registerFarmer(page);
  const markets = (await (await page.request.get(`${origin}/api/v1/ref/markets`)).json()) as Array<{
    id: number;
    name: string;
  }>;
  const commodities = (await (await page.request.get(`${origin}/api/v1/ref/commodities`)).json()) as Array<{
    id: number;
    name: string;
  }>;
  const pune = markets.find((m) => m.name === "Pune (Pimpri)")!;
  const onion = commodities.find((c) => c.name === "Onion")!;

  const freshResp = await page.request.get(
    `${origin}/api/v1/prices/forecast-card?commodity=${onion.id}&market=${pune.id}&as_of=2026-12-01`,
  );
  expect(freshResp.ok()).toBeTruthy();
  const freshJson = (await freshResp.json()) as { available: boolean; horizons: unknown[] };
  expect(freshJson.available).toBe(true);
  expect(freshJson.horizons).toHaveLength(7);

  await page.route("**/api/v1/prices/forecast-card*", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(freshJson) }),
  );

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Pune (Pimpri)");
  await page.getByLabel("Market").selectOption({ label: "Pune (Pimpri)" });
  await page.getByLabel("Commodity").selectOption({ label: "Onion" });

  await expect(page.getByText("Simple Exponential Smoothing")).toBeVisible({ timeout: 30000 });
  for (let h = 1; h <= 7; h++) {
    await expect(page.getByText(new RegExp(`\\+${h}d ·`))).toBeVisible();
  }
});

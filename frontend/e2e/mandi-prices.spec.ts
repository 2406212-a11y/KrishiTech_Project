import { randomUUID } from "node:crypto";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const origin = "http://localhost:3000";
const artifactDir =
  "C:/Users/Administrator/.gemini/antigravity/brain/60b5f91c-ee06-45c8-857a-fa0a14aaded8";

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

test("mandi page stale state shows latest reported price, history, and stale forecast banner", async ({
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

  await page.screenshot({
    path: path.join(artifactDir, "forecast-card-stale.png"),
    fullPage: true,
  });
});

test("mandi page fresh fixture distinguishes reported price from predictions and labels Typical backtest error", async ({
  page,
}) => {
  await registerFarmer(page);
  const sampleObs = [
    {
      id: 1,
      market_id: 1,
      market_name: "Pune (Pimpri)",
      state_name: "Maharashtra",
      commodity_id: 1,
      commodity_name: "Onion",
      variety_name: "Unspecified",
      unit_code: "QUINTAL",
      reported_date: "2026-11-29",
      min_price: null,
      max_price: null,
      modal_price: "3200.00",
      quality_flags: 0,
      source_name: "AGMARKNET Historical Import",
      is_simulated: false,
    },
    {
      id: 2,
      market_id: 1,
      market_name: "Pune (Pimpri)",
      state_name: "Maharashtra",
      commodity_id: 1,
      commodity_name: "Onion",
      variety_name: "Unspecified",
      unit_code: "QUINTAL",
      reported_date: "2026-11-30",
      min_price: null,
      max_price: null,
      modal_price: "3100.00",
      quality_flags: 0,
      source_name: "AGMARKNET Historical Import",
      is_simulated: false,
    },
    {
      id: 3,
      market_id: 1,
      market_name: "Pune (Pimpri)",
      state_name: "Maharashtra",
      commodity_id: 1,
      commodity_name: "Onion",
      variety_name: "Unspecified",
      unit_code: "QUINTAL",
      reported_date: "2026-12-01",
      min_price: null,
      max_price: null,
      modal_price: "3500.00",
      quality_flags: 0,
      source_name: "AGMARKNET Historical Import",
      is_simulated: false,
    },
  ];
  const freshFixture = {
    available: true,
    status: "available",
    reason: null,
    forecast_date: "2026-12-01",
    latest_reported_date: "2026-12-01",
    latest_reported_price: "3500.00",
    unit_code: "QUINTAL",
    horizons: Array.from({ length: 7 }, (_, idx) => {
      const h = idx + 1;
      const dt = new Date(Date.UTC(2026, 11, 1 + h)).toISOString().slice(0, 10);
      return {
        horizon_days: h,
        target_date: dt,
        estimated_price: String(3420 + h * 10),
        typical_backtest_error: "214.42",
        held_out_scored: 351,
        baseline_mae: "253.76",
      };
    }),
  };

  await page.route("**/api/v1/prices/latest*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([...sampleObs].reverse()),
    }),
  );
  await page.route("**/api/v1/prices/series*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(sampleObs),
    }),
  );
  await page.route("**/api/v1/prices/forecast-card*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(freshFixture),
    }),
  );

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Pune (Pimpri)");
  await page.getByLabel("Market").selectOption({ label: "Pune (Pimpri)" });
  await page.getByLabel("Commodity").selectOption({ label: "Onion" });

  await expect(page.getByText("Simple Exponential Smoothing")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/Latest reported price:/)).toBeVisible();
  await expect(page.getByText(/Estimated: ₹3,430\/quintal/)).toBeVisible();
  await expect(page.getByText(/Typical backtest error: ₹214\.42\/quintal/).first()).toBeVisible();
  await expect(page.getByText("3 historical observations")).toBeVisible();
  for (let h = 1; h <= 7; h++) {
    await expect(page.getByText(new RegExp(`\\+${h}d ·`))).toBeVisible();
  }

  await page.screenshot({
    path: path.join(artifactDir, "forecast-card-fresh.png"),
    fullPage: true,
  });
});

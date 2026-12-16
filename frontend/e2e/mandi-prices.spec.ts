import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const origin = "http://localhost:3000";

const MARKETS = [
  { id: 1, name: "Pune (Pimpri)", state_id: 1, district_id: 1 },
  { id: 2, name: "Lasalgaon", state_id: 1, district_id: 2 },
];

const COMMODITIES = [
  { id: 1, name: "Onion" },
  { id: 2, name: "Tomato" },
];

function obs(id: number, marketId: number, marketName: string, reportedDate: string, modal: string) {
  return {
    id,
    market_id: marketId,
    market_name: marketName,
    state_name: "Maharashtra",
    commodity_id: 1,
    commodity_name: "Onion",
    variety_name: "Unspecified",
    unit_code: "QUINTAL",
    reported_date: reportedDate,
    min_price: null,
    max_price: null,
    modal_price: modal,
    quality_flags: 0,
    source_name: "AGMARKNET Historical Import",
    is_simulated: false,
  };
}

const PUNE_SERIES = [
  obs(1, 1, "Pune (Pimpri)", "2026-11-29", "3200.00"),
  obs(2, 1, "Pune (Pimpri)", "2026-11-30", "3100.00"),
  obs(3, 1, "Pune (Pimpri)", "2026-12-01", "3500.00"),
];

const LASALGAON_SERIES = [
  obs(4, 2, "Lasalgaon", "2026-11-30", "2400.00"),
  obs(5, 2, "Lasalgaon", "2026-12-01", "2600.00"),
];

const FRESH_PUNE_FORECAST = {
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

const STALE_PUNE_FORECAST = {
  available: false,
  status: "unavailable",
  reason: "Forecast unavailable — latest report is more than seven days old",
  forecast_date: "2026-12-10",
  latest_reported_date: "2026-12-01",
  latest_reported_price: "3500.00",
  unit_code: "QUINTAL",
  horizons: [],
};

async function registerFarmerAndStubRefs(page: Page) {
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

  await page.route("**/api/v1/ref/markets*", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MARKETS) }),
  );
  await page.route("**/api/v1/ref/commodities*", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(COMMODITIES) }),
  );
}

test("mandi page stale fixture shows latest reported price, history, and stale forecast banner", async ({
  page,
}, testInfo) => {
  await registerFarmerAndStubRefs(page);
  await page.route("**/api/v1/prices/latest*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([...PUNE_SERIES].reverse()),
    }),
  );
  await page.route("**/api/v1/prices/series*", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(PUNE_SERIES) }),
  );
  await page.route("**/api/v1/prices/forecast-card*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(STALE_PUNE_FORECAST),
    }),
  );

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Pune (Pimpri)");
  await page.getByLabel("Market").selectOption("1");
  await page.getByLabel("Commodity").selectOption("1");

  await expect(page.getByText("3 historical observations")).toBeVisible();
  await expect(page.getByText("₹3,500/quintal").first()).toBeVisible();
  await expect(page.getByText(/1 December 2026/).first()).toBeVisible();
  await expect(
    page.getByText("Forecast unavailable — latest report is more than seven days old"),
  ).toBeVisible();

  await page.screenshot({ path: testInfo.outputPath("forecast-card-stale.png"), fullPage: true });
});

test("mandi page fresh fixture distinguishes reported price from predictions and labels Typical backtest error", async ({
  page,
}, testInfo) => {
  await registerFarmerAndStubRefs(page);
  await page.route("**/api/v1/prices/latest*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([...PUNE_SERIES].reverse()),
    }),
  );
  await page.route("**/api/v1/prices/series*", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(PUNE_SERIES) }),
  );
  await page.route("**/api/v1/prices/forecast-card*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(FRESH_PUNE_FORECAST),
    }),
  );

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Pune (Pimpri)");
  await page.getByLabel("Market").selectOption("1");
  await page.getByLabel("Commodity").selectOption("1");

  await expect(page.getByText("Simple Exponential Smoothing")).toBeVisible();
  await expect(page.getByText(/Latest reported price:/)).toBeVisible();
  await expect(page.getByText(/Estimated: ₹3,430\/quintal/)).toBeVisible();
  await expect(page.getByText(/Typical backtest error: ₹214\.42\/quintal/).first()).toBeVisible();
  await expect(page.getByText("3 historical observations")).toBeVisible();
  for (let h = 1; h <= 7; h++) {
    await expect(page.getByText(new RegExp(`\\+${h}d ·`))).toBeVisible();
  }

  await page.screenshot({ path: testInfo.outputPath("forecast-card-fresh.png"), fullPage: true });
});

test("filter switch clears old prices, renders history while forecast is pending or failed, and ignores late responses", async ({
  page,
}) => {
  await registerFarmerAndStubRefs(page);

  let releaseOldPune!: () => void;
  const oldPuneGate = new Promise<void>((resolve) => {
    releaseOldPune = resolve;
  });

  let releaseLasalgaonLatest!: () => void;
  const lasalgaonLatestGate = new Promise<void>((resolve) => {
    releaseLasalgaonLatest = resolve;
  });

  let releaseLasalgaonForecast!: () => void;
  const lasalgaonForecastGate = new Promise<void>((resolve) => {
    releaseLasalgaonForecast = resolve;
  });

  let markPuneFulfilled!: () => void;
  const puneFulfilled = new Promise<void>((resolve) => {
    markPuneFulfilled = resolve;
  });

  let lasalgaonLatestCount = 0;

  await page.route("**/api/v1/prices/latest*", async (route) => {
    const url = new URL(route.request().url());
    const market = url.searchParams.get("market");
    if (market === "2") {
      lasalgaonLatestCount += 1;
      if (lasalgaonLatestCount === 1) {
        await lasalgaonLatestGate;
        return route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "latest_error", message: "Could not load market prices." } }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([...LASALGAON_SERIES].reverse()),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([...PUNE_SERIES].reverse()),
    });
  });

  await page.route("**/api/v1/prices/series*", async (route) => {
    const market = new URL(route.request().url()).searchParams.get("market");
    if (market === "1") {
      await oldPuneGate;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(PUNE_SERIES),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(LASALGAON_SERIES),
    });
  });

  await page.route("**/api/v1/prices/forecast-card*", async (route) => {
    const market = new URL(route.request().url()).searchParams.get("market");
    if (market === "1") {
      await oldPuneGate;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(FRESH_PUNE_FORECAST),
      });
      markPuneFulfilled();
      return;
    }
    await lasalgaonForecastGate;
    return route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ error: { code: "forecast_error", message: "Upstream error" } }),
    });
  });

  await page.goto("/farmer/prices");
  await expect(page.getByLabel("Market")).toContainText("Lasalgaon");

  // Wait for initial Pune series/forecast to finish? No, initial load uses market=1 too, so hold after initial or select market=1:
  // Trigger selection A (Pune), then immediately switch to Lasalgaon while Lasalgaon latest is gated
  await page.getByLabel("Market").selectOption("1");
  await page.getByLabel("Market").selectOption("2");

  // Old prices cleared immediately and loading state shown while Lasalgaon latest is pending
  await expect(page.getByText("₹3,500/quintal")).toHaveCount(0);
  await expect(page.getByText("Loading market prices...")).toBeVisible();

  // Fail Lasalgaon latest -> clear error shown and old prices stay cleared
  releaseLasalgaonLatest();
  await expect(page.locator("#main").getByRole("alert")).toContainText("Could not load market prices.");
  await expect(page.getByText("₹3,500/quintal")).toHaveCount(0);

  // Switch Commodity -> Lasalgaon latest + series succeed while forecast is held open
  await page.getByLabel("Commodity").selectOption("1");
  await expect(page.getByText("2 historical observations")).toBeVisible();
  await expect(page.getByText("₹2,600/quintal").first()).toBeVisible();
  await expect(page.getByText("Loading 7-day forecast...")).toBeVisible();

  // Fail Lasalgaon forecast -> chart & reported prices stay visible, forecast card shows unavailable
  releaseLasalgaonForecast();
  await expect(page.getByText("Forecast unavailable right now.")).toBeVisible();
  await expect(page.getByText("2 historical observations")).toBeVisible();
  await expect(page.getByText("₹2,600/quintal").first()).toBeVisible();

  // Release delayed Pune responses and wait for explicit route fulfillment event
  releaseOldPune();
  await puneFulfilled;

  await expect(page.getByText("2 historical observations")).toBeVisible();
  await expect(page.getByText("₹2,600/quintal").first()).toBeVisible();
  await expect(page.getByText("Forecast unavailable right now.")).toBeVisible();
  await expect(page.getByText("Simple Exponential Smoothing")).toHaveCount(0);
  await expect(page.getByText("₹3,500/quintal")).toHaveCount(0);
});

import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type Page } from "@playwright/test";

const origin = "http://localhost:3000";
const password = "Onion-Harvest-2027";

async function data<T>(response: APIResponse): Promise<T> {
  expect(response.ok(), `${response.url()}: ${await response.text()}`).toBeTruthy();
  return response.json() as Promise<T>;
}

async function write<T>(page: Page, path: string, body: object) {
  const cookies = await page.context().cookies(origin);
  return data<T>(
    await page.request.fetch(`${origin}/api/v1${path}`, {
      method: "POST",
      data: body,
      headers: {
        Origin: origin,
        "X-CSRF-Token": cookies.find((cookie) => cookie.name === "kt_csrf")?.value ?? "",
      },
    }),
  );
}

type Ref = { id: number; name: string; code: string };

test("onion harvest window suggestion and manual fallback on mobile", { tag: "@mobile" }, async ({ page: farmer }) => {
  const tag = randomUUID().slice(0, 8);
  await write(farmer, "/auth/register/farmer", {
    full_name: `Onion Grower ${tag}`,
    phone: `9${Math.floor(100000000 + Math.random() * 900000000)}`,
    password,
  });

  async function refs(path: string) {
    return data<Ref[]>(await farmer.request.get(`${origin}/api/v1/ref/${path}`));
  }

  const [states, crops, units] = await Promise.all([refs("states"), refs("crops"), refs("units")]);
  const mh = states.find((s) => s.code === "MH")!;
  const districts = await refs(`districts?state=${mh.id}`);
  const akola = districts.find((d) => d.name === "Akola")!;
  const onion = crops.find((c) => c.name === "Onion")!;
  const acre = units.find((u) => u.code === "ACRE")!;
  const kg = units.find((u) => u.code === "KG")!;

  const farm = await write<{ id: string }>(farmer, "/farms", {
    name: `Akola Farm ${tag}`,
    state_id: mh.id,
    district_id: akola.id,
  });
  const plot = await write<{ id: string }>(farmer, `/farms/${farm.id}/plots`, {
    name: "Kharif Plot",
    area: "2",
    area_unit_id: acre.id,
  });
  const cycle = await write<{ id: string }>(farmer, "/crop-cycles", {
    plot_id: plot.id,
    crop_id: onion.id,
    season: "kharif",
    sowing_date: "2026-06-10",
    cultivated_area: "1",
    area_unit_id: acre.id,
  });
  await write(farmer, `/crop-cycles/${cycle.id}/harvest-estimates`, {
    window_start: "2026-10-15",
    window_end: "2026-10-25",
    quantity_low: "400",
    quantity_high: "550",
    unit_id: kg.id,
  });

  await farmer.goto(`/farmer/crops/${cycle.id}`);
  await expect(farmer.getByText("No suggestion available")).toBeVisible();

  // Future transplanting date rejected with field error
  const futureDate = new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10);
  await farmer.getByLabel("Variety").fill("Bhima Shubhra");
  await farmer.getByLabel("Season").selectOption("kharif");
  await farmer.getByLabel("Transplanting date").fill(futureDate);
  await farmer.getByRole("button", { name: "Save planting info" }).click();
  await expect(farmer.locator("#main").getByRole("alert")).toContainText("future");

  // Eligible transplanting date 2026-07-01 -> 2026-10-19 to 2026-10-24 with ICAR source
  await farmer.getByLabel("Transplanting date").fill("2026-07-01");
  await farmer.getByRole("button", { name: "Save planting info" }).click();
  await expect(farmer.getByText("Suggested harvest window")).toBeVisible();
  await expect(farmer.getByText("2026-10-19 to 2026-10-24")).toBeVisible();
  await expect(farmer.locator('a[href="https://www.icar.gov.in/en/node/2135"]')).toBeVisible();

  // Use suggested dates, edit end date, save, and verify after reload
  await farmer.getByRole("button", { name: "Use suggested dates" }).click();
  await expect(farmer.getByLabel("Harvest window start")).toHaveValue("2026-10-19");
  await expect(farmer.getByLabel("Harvest window end")).toHaveValue("2026-10-24");
  await farmer.getByLabel("Harvest window end").fill("2026-10-26");
  await farmer.getByRole("button", { name: "Save estimate" }).click();
  await expect(farmer.getByText("Saved: 2026-10-19 to 2026-10-26")).toBeVisible();
  await farmer.reload();
  await expect(farmer.getByText("Saved: 2026-10-19 to 2026-10-26")).toBeVisible();
  const afterSave = await data<{
    current_estimate: { quantity_low: string | null; quantity_high: string | null; unit_id: number | null } | null;
  }>(await farmer.request.get(`${origin}/api/v1/crop-cycles/${cycle.id}`));
  expect(Number(afterSave.current_estimate?.quantity_low)).toBe(400);
  expect(Number(afterSave.current_estimate?.quantity_high)).toBe(550);
  expect(afterSave.current_estimate?.unit_id).toBe(kg.id);

  // Unknown variety -> No suggestion available, manual entry works
  await farmer.getByLabel("Variety").fill("Unknown Onion");
  await farmer.getByRole("button", { name: "Save planting info" }).click();
  await expect(farmer.getByText("No suggestion available")).toBeVisible();
  await farmer.getByLabel("Harvest window start").fill("2026-11-01");
  await farmer.getByLabel("Harvest window end").fill("2026-11-06");
  await farmer.getByRole("button", { name: "Save estimate" }).click();
  await expect(farmer.getByText("Saved: 2026-11-01 to 2026-11-06")).toBeVisible();
});

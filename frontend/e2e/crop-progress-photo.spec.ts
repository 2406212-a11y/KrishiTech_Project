import { randomUUID } from "node:crypto";
import { expect, test, type APIResponse, type Page } from "@playwright/test";

const origin = "http://localhost:3000";
const password = "Crop-Photo-2027";

// 1x1 valid PNG
const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64",
);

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

test("record crop progress update with preview, remove, text-only, and photo persisted on mobile", { tag: "@mobile" }, async ({ page: farmer }) => {
  const tag = randomUUID().slice(0, 8);
  await write(farmer, "/auth/register/farmer", {
    full_name: `Progress Grower ${tag}`,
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

  const farm = await write<{ id: string }>(farmer, "/farms", {
    name: `Photo Farm ${tag}`,
    state_id: mh.id,
    district_id: akola.id,
  });
  const plot = await write<{ id: string }>(farmer, `/farms/${farm.id}/plots`, {
    name: "Plot A",
    area: "1",
    area_unit_id: acre.id,
  });
  const cycle = await write<{ id: string }>(farmer, "/crop-cycles", {
    plot_id: plot.id,
    crop_id: onion.id,
    sowing_date: "2026-06-15",
    cultivated_area: "1",
    area_unit_id: acre.id,
  });

  await farmer.goto(`/farmer/crops/${cycle.id}`);
  await expect(farmer.getByText("Record progress update")).toBeVisible();

  // Preview and remove a photo, then submit a text-only update
  await farmer.getByLabel("Photo (optional, JPG or PNG)").setInputFiles({
    name: "preview-only.png",
    mimeType: "image/png",
    buffer: TINY_PNG,
  });
  await expect(farmer.getByAltText("Selected crop progress photo")).toBeVisible();
  await farmer.getByRole("button", { name: "Remove photo" }).click();
  await expect(farmer.getByAltText("Selected crop progress photo")).toHaveCount(0);

  await farmer.getByLabel("Notes").fill("Text-only field check");
  await farmer.getByRole("button", { name: "Add update" }).click();
  await expect(farmer.getByText("Text-only field check")).toBeVisible();

  // Attach a photo, preview it, save with stage + notes, and verify after reload
  await farmer.locator("form").filter({ hasText: "Add update" }).locator("select").selectOption("flowering");
  await farmer.getByLabel("Notes").fill("Healthy flowering with photo");
  await farmer.getByLabel("Photo (optional, JPG or PNG)").setInputFiles({
    name: "crop-stage.png",
    mimeType: "image/png",
    buffer: TINY_PNG,
  });
  await expect(farmer.getByAltText("Selected crop progress photo")).toBeVisible();

  await farmer.getByRole("button", { name: "Add update" }).click();
  await expect(farmer.getByText("Healthy flowering with photo")).toBeVisible();

  await farmer.reload();
  await expect(farmer.getByText("Healthy flowering with photo")).toBeVisible();
  const savedImg = farmer.locator("img[alt^='Crop progress on ']").first();
  await expect(savedImg).toBeVisible();
  await expect(savedImg).toHaveAttribute("src", /\/api\/v1\/media\/.+\/content/);
  const loaded = await savedImg.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0);
  expect(loaded).toBe(true);
});

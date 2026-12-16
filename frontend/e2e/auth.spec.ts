import { expect, test, type Page } from "@playwright/test";

// Exact path matchers ("/register/farmer" must not count as "/farmer").
const at = (path: string) => new RegExp(`^http://localhost:3000${path.replace(/[?]/g, "\\?")}$`);

const PASSWORD = "Mango-Harvest-2027";
const uniquePhone = () => `9${Math.floor(100000000 + Math.random() * 899999999)}`;

async function registerFarmer(page: Page, phone = uniquePhone()) {
  await page.goto("/register/farmer");
  await page.getByLabel("Full name").fill("Niraj Naik");
  await page.getByLabel("Mobile number").fill(phone);
  await page.getByLabel("State").selectOption({ label: "Goa" });
  await expect(page.getByLabel("District")).toBeEnabled();
  await page.getByLabel("District").selectOption({ label: "North Goa" });
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create farmer account" }).click();
  await expect(page).toHaveURL(at("/farmer"));
  return phone;
}

test("farmer registers, stays signed in, signs out", async ({ page }) => {
  const phone = await registerFarmer(page);
  await expect(page.getByRole("heading", { name: "Namaskar, Niraj" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Namaskar, Niraj" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(at("/login"));
  await page.goto("/farmer");
  await expect(page).toHaveURL(at("/login?next=%2Ffarmer"));

  await page.getByLabel("Email or mobile number").fill(phone);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(at("/farmer"));
});

test("login shows field validation and a generic error for wrong credentials", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Enter your email or mobile number.")).toBeVisible();
  await page.getByLabel("Email or mobile number").fill("9000000001");
  await page.getByLabel("Password").fill("Wrong-Password-1");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("The phone/email or password is not correct.")).toBeVisible();
  await expect(page.getByText("There is no admin option at registration.", { exact: false })).toBeVisible();
});

test("server-side password policy message is shown on the field", async ({ page }) => {
  await page.goto("/register/farmer");
  await page.getByLabel("Full name").fill("Niraj Naik");
  await page.getByLabel("Mobile number").fill(uniquePhone());
  await page.getByLabel("Password", { exact: true }).fill("password123");
  await page.getByLabel("Repeat password").fill("password123");
  await page.getByRole("button", { name: "Create farmer account" }).click();
  await expect(page.getByText("This password is too common.", { exact: false })).toBeVisible();
});

test("buyer registers unverified and cannot open the farmer area", async ({ page }) => {
  await page.goto("/register/buyer");
  await page.getByLabel("Business name").fill("Mandovi Fresh Foods");
  await page.getByLabel("Contact person").fill("Ana D'Souza");
  await page.getByLabel("Email").fill(`ana+${Date.now()}@mandovi.example`);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create buyer account" }).click();
  await expect(page).toHaveURL(at("/buyer"));
  await expect(page.getByText("Verification not started")).toBeVisible();
  await expect(page.getByText("Verification required to contact farmers")).toBeVisible();
  await page.goto("/farmer");
  await expect(page).toHaveURL(at("/buyer"));
  await page.goto("/admin");
  await expect(page).toHaveURL(at("/buyer"));
});

test("admin signs in, sees users and the configurable crop lifecycle", async ({ page, browser }) => {
  const farmerPage = await browser.newPage();
  const phone = await registerFarmer(farmerPage);
  await farmerPage.close();

  await page.goto("/login");
  await page.getByLabel("Email or mobile number").fill("e2e-admin@krishitech.local");
  await page.getByLabel("Password").fill("Konkan-Server-2027");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(at("/admin"));
  await page.getByRole("link", { name: "Users", exact: true }).click();
  await page.getByPlaceholder("Name, email, phone or business").fill(phone.slice(-6));
  await expect(page.getByRole("cell", { name: `+91${phone}` })).toBeVisible();

  await page.getByRole("link", { name: "Crops & lifecycle" }).click();
  const banana = page.getByRole("row", { name: /Banana/ });
  await expect(banana).toContainText("Perennial");
  await expect(banana).toContainText("Single harvest");
});

test("farmer cannot open the admin area", async ({ page }) => {
  await registerFarmer(page);
  await page.goto("/admin/users");
  await expect(page).toHaveURL(at("/farmer"));
});

test("@mobile farmer gets the bottom navigation on a phone", async ({ page }) => {
  await registerFarmer(page);
  const nav = page.getByRole("navigation", { name: "Farmer quick navigation" });
  await expect(nav).toBeVisible();
  await nav.getByRole("button", { name: "More" }).click();
  await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
  await page.screenshot({ path: "test-results/mobile-farmer-menu.png" });
});

test("visual capture of key screens", async ({ page }) => {
  for (const [path, name] of [["/login", "login"], ["/register/farmer", "register-farmer"], ["/design-system", "design-system"]] as const) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `test-results/${name}.png`, fullPage: true });
  }
  await registerFarmer(page);
  await page.screenshot({ path: "test-results/farmer-dashboard.png", fullPage: true });
});

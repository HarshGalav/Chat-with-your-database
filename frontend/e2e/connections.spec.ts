import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

// The "user database" is the local demo_db: demo_reader can only read, demo_owner owns the tables.
function env(name: string): string {
  if (process.env[name]) return process.env[name];
  const line = readFileSync("../.env", "utf8")
    .split("\n")
    .find((l) => l.startsWith(`${name}=`));
  if (!line) throw new Error(`${name} is not set`);
  return line.slice(name.length + 1).trim();
}

async function register(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "No account? Create one" }).click();
  await page.getByLabel("Email").fill(`e2e-db-${crypto.randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();
}

async function fillConnection(page: Page, user: string, password: string) {
  await page.getByLabel("Host", { exact: true }).fill("localhost");
  await page.getByLabel("Port", { exact: true }).fill("5433");
  await page.getByLabel("Database", { exact: true }).fill("demo_db");
  await page.getByLabel("User", { exact: true }).fill(user);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("combobox", { name: "SSL" }).selectOption("disable");
  await page.getByRole("button", { name: "Test connection" }).click();
}

test("connect a read-only database, ask about it, then disconnect", async ({ page }) => {
  await register(page);
  await page.getByRole("link", { name: "Databases" }).click();
  await expect(page.getByRole("heading", { name: "Databases" })).toBeVisible();

  // A login that can change data is refused, with the reason.
  await fillConnection(page, "demo_owner", env("DEMO_OWNER_PASSWORD"));
  await expect(page.getByRole("alert").filter({ hasText: "can change data" })).toBeVisible();

  await fillConnection(page, "demo_reader", env("DEMO_READER_PASSWORD"));
  await expect(page.getByText("Connected, and the user is read-only.")).toBeVisible();
  await page.getByRole("checkbox", { name: "lending" }).uncheck();
  await page.getByRole("checkbox", { name: "store" }).check();
  await page.getByLabel("Name", { exact: true }).fill("My shop");
  await page.getByRole("button", { name: "Save database" }).click();
  await expect(page.getByRole("list", { name: "Your databases" })).toContainText("My shop");

  // The schema page and the chat use the chosen database.
  await page.getByRole("link", { name: "Schema" }).click();
  await page.getByRole("combobox", { name: "Database" }).selectOption({ label: "My shop" });
  await expect(page.getByRole("heading", { name: "store.customers" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "lending.loans" })).toHaveCount(0);

  // Describe a table in your own words, and hide another one from the model.
  await page.getByRole("button", { name: "Edit store.customers" }).click();
  await page.getByLabel("Description of store.customers").fill("People who bought something from us");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("People who bought something from us")).toBeVisible();
  await page.getByRole("button", { name: "Edit store.refunds" }).click();
  await page.getByRole("checkbox", { name: /Hide this table/ }).check();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.locator("[id='store.refunds']").getByText("Hidden from the model")).toBeVisible();

  await page.getByRole("link", { name: "Chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ask about My shop" })).toBeVisible();
  await page.getByLabel("Your question").fill("Show 20 customers with their city");
  await page.getByLabel("Your question").press("Enter");
  await expect(page.getByText(/^20 rows/)).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Database" })).toBeDisabled(); // a conversation stays on one database

  // Privacy switches: no summary means no rows go to the model.
  await page.getByRole("link", { name: "Databases" }).click();
  await page.getByText("Settings: notes for the model and privacy").click();
  await page.getByRole("checkbox", { name: /Up to 20 result rows/ }).uncheck();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();

  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Disconnect My shop" }).click();
  await expect(page.getByRole("list", { name: "Your databases" })).not.toContainText("My shop");
});

test("the demo account cannot connect a database", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await page.getByRole("link", { name: "Databases" }).click();
  await expect(page.getByText("The demo account can only use the sample database.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Test connection" })).toHaveCount(0);
});

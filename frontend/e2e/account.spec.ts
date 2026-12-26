import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "correct horse battery";

async function register(page: Page): Promise<string> {
  const email = `e2e-acct-${crypto.randomUUID()}@example.com`;
  await page.goto("/login");
  await page.getByRole("button", { name: "No account? Create one" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();
  return email;
}

test("account page: usage, own LLM key, and deleting the account", async ({ page }) => {
  const email = await register(page);
  await page.getByRole("link", { name: "Account" }).click();
  await expect(page.getByRole("heading", { name: "Account" })).toBeVisible();
  await expect(page.getByText(/0 of \d+ questions used today/)).toBeVisible();

  await page.getByLabel("API key").fill("gsk_not_a_real_key_123");
  await page.getByRole("button", { name: "Save key" }).click();
  await expect(page.getByText("Using Groq")).toBeVisible();
  await expect(page.getByText(/No daily limit/)).toBeVisible();
  await page.getByRole("button", { name: "Remove key" }).click();
  await expect(page.getByText("Using Groq")).toHaveCount(0);

  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByLabel("Your password").fill(PASSWORD);
  await page.getByRole("button", { name: "Delete everything" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText("Invalid email or password");
});

test("privacy and terms pages are public, and reset needs email to be set up", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("link", { name: "Privacy" }).click();
  await expect(page.getByRole("heading", { name: "What is sent to the language model" })).toBeVisible();
  await page.goto("/terms");
  await expect(page.getByRole("heading", { name: "Connecting a database" })).toBeVisible();

  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot your password?" }).click();
  await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
  // A click that lands before React hydrates the page does a plain form submit, which reloads
  // the empty form. Retry until the API's answer shows up.
  await expect(async () => {
    await page.getByLabel("Email").fill("someone@example.com");
    await page.getByRole("button", { name: "Send link" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "not set up" })).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 30_000 });
});

test("landing page: try the sample database without signing up", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Ask your Postgres database questions in plain English" })).toBeVisible();
  await page.getByRole("button", { name: "Try the sample database" }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();
  // Signed in: the landing page sends you to the app.
  await page.goto("/");
  await expect(page).toHaveURL(/\/chat$/);
});

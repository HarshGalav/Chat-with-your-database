import { expect, test, type Page } from "@playwright/test";

async function startDemo(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Try the demo" }).click();
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();
}

async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.getByLabel("Your question").press("Enter");
}

test("signed-out visitors are sent to the login page", async ({ page }) => {
  await page.goto("/chat");
  await expect(page).toHaveURL(/\/login$/);
});

test("register, sign out and sign in again", async ({ page }) => {
  const email = `e2e-${crypto.randomUUID()}@example.com`;
  await page.goto("/login");
  await page.getByRole("button", { name: "No account? Create one" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("wrong password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText("Invalid email or password");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(email)).toBeVisible();
});

test("ask an example question and get a stat, SQL and feedback", async ({ page }) => {
  await startDemo(page);
  await page.getByRole("button", { name: "How many loans are 90+ days overdue?" }).click();
  await expect(page.getByText("3,215")).toBeVisible(); // stat tile, Indian number format
  await expect(page.getByText("90+ days overdue", { exact: true })).toBeVisible(); // assumption
  await page.getByText("SQL", { exact: true }).click();
  await expect(page.locator("pre")).toContainText("days_past_due >= 90");
  // the button updates at once; wait for the save itself, or the reload below can cancel it
  const saved = page.waitForResponse((r) => r.url().includes("/feedback") && r.ok());
  await page.getByRole("button", { name: "Good answer" }).click();
  await expect(page.getByRole("button", { name: "Good answer" })).toHaveAttribute("aria-pressed", "true");
  await saved;

  // the conversation is saved and titled after the question
  await page.reload();
  // the sidebar entry, not the example-question button with the same text
  const conversations = page.getByRole("complementary", { name: "Conversations" });
  await conversations.getByRole("button", { name: "How many loans are 90+ days overdue?", exact: true }).click();
  await expect(page.getByRole("button", { name: "Good answer" })).toHaveAttribute("aria-pressed", "true");
});

test("bar chart, table toggle and CSV export", async ({ page }) => {
  await startDemo(page);
  await ask(page, "Number of loans by product");
  await expect(page.getByRole("figure", { name: /bar chart/ })).toBeVisible();
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await expect(page.getByRole("region", { name: "Query results" }).getByRole("row")).toHaveCount(6); // header + 5
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "CSV" }).click();
  expect((await download).suggestedFilename()).toBe("query-result.csv");
});

test("line chart labels months, not raw timestamps", async ({ page }) => {
  await startDemo(page);
  await ask(page, "Monthly revenue");
  await page.getByText("SQL", { exact: true }).click();
  await page.getByRole("button", { name: "Edit SQL" }).click();
  // date_trunc without ::date returns timestamps, which the API sends as ISO strings
  await page.getByLabel("Edit SQL").fill(
    "SELECT date_trunc('month', ordered_at) AS month, count(*) AS orders FROM store.orders GROUP BY 1 ORDER BY 1",
  );
  await page.getByRole("button", { name: "Run" }).click();
  const chart = page.getByRole("figure", { name: /line chart/ }).last();
  await expect(chart).toContainText(/[A-Z][a-z]{2} 20\d\d/);
  await expect(chart).not.toContainText("T00:00");
  // The answer card can still be re-rendering, which swallows a click: retry until it takes.
  const table = page.getByRole("button", { name: "Table", exact: true }).last();
  await expect(async () => {
    await table.click();
    await expect(table).toHaveAttribute("aria-pressed", "true", { timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.getByRole("region", { name: "Query results" }).last()).not.toContainText("T00:00");
});

test("edited SQL goes through the same safety checks", async ({ page }) => {
  await startDemo(page);
  await ask(page, "Number of loans by product");
  await page.getByText("SQL", { exact: true }).click();
  await page.getByRole("button", { name: "Edit SQL" }).click();
  await page.getByLabel("Edit SQL").fill("DELETE FROM lending.loans");
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "safety check" })).toBeVisible();

  await page.getByLabel("Edit SQL").fill("SELECT region, count(*) AS branches FROM lending.branches GROUP BY region");
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText("Edited query: 4 rows")).toBeVisible();
});

test("ambiguous question gets a clarifying question", async ({ page }) => {
  await startDemo(page);
  await ask(page, "Which is the best product?");
  await expect(page.getByText("I need a bit more detail")).toBeVisible();
  await expect(page.getByText("Best by which measure")).toBeVisible();
});

test("schema browser and history", async ({ page }) => {
  await startDemo(page);
  await ask(page, "How many loans are overdue?");
  await expect(page.getByText("3,215")).toBeVisible();

  await page.getByRole("link", { name: "Schema" }).click();
  await expect(page.getByRole("heading", { name: "lending.loans" })).toBeVisible();
  await page.getByLabel("Filter tables and columns").fill("refund");
  await expect(page.getByRole("heading", { name: "store.refunds" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "lending.loans" })).toBeHidden();

  await page.getByRole("link", { name: "History" }).click();
  await expect(page.getByText("How many loans are overdue?")).toBeVisible();
  await expect(page.getByText("OK", { exact: true })).toBeVisible();
});

test("dark mode toggle", async ({ page }) => {
  await startDemo(page);
  const html = page.locator("html");
  const wasDark = (await html.getAttribute("class"))?.includes("dark") ?? false;
  await page.getByRole("button", { name: "Toggle dark mode" }).click();
  await expect(html).toHaveClass(wasDark ? /^(?!.*dark)/ : /dark/);
});

test("keyboard only: sign in as demo and ask", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Try the demo" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Your question")).toBeVisible();
  await page.getByLabel("Your question").focus();
  await page.keyboard.type("How many loans are overdue?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("3,215")).toBeVisible();
});

test("mobile layout puts conversations in a sheet @mobile", async ({ page }) => {
  await startDemo(page);
  await ask(page, "How many loans are overdue?");
  await expect(page.getByText("3,215")).toBeVisible();
  await page.getByRole("button", { name: "Conversations" }).click();
  await expect(page.getByRole("dialog").getByText("How many loans are overdue?")).toBeVisible();
});

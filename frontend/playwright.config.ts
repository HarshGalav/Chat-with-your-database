import { randomBytes } from "node:crypto";
import { defineConfig, devices } from "@playwright/test";

// End-to-end tests run against a real API and database with the fake LLM, so they need no
// model or API key: only Postgres from `docker compose up -d db`. Ports differ from the dev servers.
const API_PORT = 8002;
const WEB_PORT = 3001;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 }, // the default 5 s is too tight on a loaded laptop or a CI runner
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://localhost:${WEB_PORT}`, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, grepInvert: /@mobile/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
  webServer: [
    {
      command: `uv run uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://localhost:${API_PORT}/health`,
      env: {
        LLM_PROVIDER: "fake",
        ALLOWED_ORIGINS: `http://localhost:${WEB_PORT}`,
        GUESTS_PER_MINUTE: "1000",
        ASKS_PER_MINUTE: "1000",
        GUEST_ASKS_PER_MINUTE: "1000",
        CONNECTS_PER_MINUTE: "1000",
        // A throwaway key per run (Fernet wants 32 bytes in URL-safe base64), and the local test
        // database is on a private address.
        CONNECTION_ENCRYPTION_KEY: randomBytes(32).toString("base64").replace(/\+/g, "-").replace(/\//g, "_"),
        ALLOW_PRIVATE_DB_HOSTS: "true",
      },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx next build && npx next start -p ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}/login`,
      env: { API_URL: `http://localhost:${API_PORT}`, NEXT_TELEMETRY_DISABLED: "1" },
      reuseExistingServer: false,
      timeout: 300_000,
    },
  ],
});

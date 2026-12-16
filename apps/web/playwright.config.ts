import { defineConfig, devices } from "@playwright/test";

// End-to-end: the real API (FastAPI + Postgres) serving the built web app, with a small
// fixed set of demo jobs. No LLM key and no embedding download, so runs are deterministic:
// drafts come from the template and are judged by the rules judge.
const PORT = 8765;
const DATABASE_URL =
  process.env.E2E_DATABASE_URL ?? process.env.DATABASE_URL ?? "postgresql+psycopg://skillproof:skillproof@localhost:5432/skillproof_e2e";

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "off",
    ...(process.env.PW_CHROMIUM ? { launchOptions: { executablePath: process.env.PW_CHROMIUM } } : {}),
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command:
      "bun run build && cd ../api && uv run alembic upgrade head && uv run python -m app.seed_demo && " +
      `uv run uvicorn app.main:app --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/v1/health/ready`,
    timeout: 180_000,
    reuseExistingServer: !process.env.CI,
    env: {
      DATABASE_URL,
      STATIC_DIR: new URL("./dist", import.meta.url).pathname,
      EMBEDDING_BACKEND: "hashing",
      LLM_API_KEY: "",
      GROQ_API_KEY: "",
      RATE_LIMITS: "false",
      APP_ENV: "test",
    },
  },
});

import { defineConfig, devices } from "@playwright/test";

// Runs the real stack: fresh local PostgreSQL → FastAPI (port 8000) → Next.js production build (port 3000).
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, grepInvert: /@mobile/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
  webServer: [
    { command: "bash e2e/start-backend.sh", url: "http://localhost:8000/api/v1/health/ready", timeout: 120_000, reuseExistingServer: false },
    { command: "npx next start -p 3000", url: "http://localhost:3000/login", timeout: 120_000, reuseExistingServer: false, env: { BACKEND_ORIGIN: "http://localhost:8000" } },
  ],
});

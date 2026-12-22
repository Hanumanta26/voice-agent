import { defineConfig, devices } from "@playwright/test";

const PORT = 3100;

/**
 * End-to-end tests for the main flows. They run against a production build of the web app; every call the browser makes
 * to the API (/api/backend/...) is answered by fixtures in e2e/mock-api.ts, so no backend, database or voice runtime is needed.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, grepInvert: /@mobile/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
  webServer: {
    command: `npm run build && npm run start -- --port ${PORT}`,
    url: `http://localhost:${PORT}/login`,
    reuseExistingServer: !process.env.CI,
    timeout: 240_000,
    // Its own build folder, so a running `next dev` is never disturbed. The API address is never reached.
    env: { NEXT_DIST_DIR: ".next-e2e", API_URL: "http://127.0.0.1:9",
      GOOGLE_CLIENT_ID: "playwright-client", GOOGLE_REDIRECT_URL: `http://localhost:${PORT}/api/auth/google/callback` },
  },
});

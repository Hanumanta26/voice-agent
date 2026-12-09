import { expect, test } from "@playwright/test";
import { ORG_ID, mockApi, org, signIn } from "./mock-api";

test("visitors can explore the sample dashboard without customer API access @mobile", async ({ page }) => {
  const seen = await mockApi(page);
  await page.goto("/");
  await page.getByRole("link", { name: "Explore the platform" }).click();
  await expect(page.getByRole("heading", { name: "Explore the platform" })).toBeVisible();
  await expect(page.getByText("Calls this week")).toBeVisible();
  await page.getByRole("tab", { name: "Playground" }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText("Talk to this agent with a free account")).toBeVisible();
  expect(seen.filter((r) => r.path.includes("/orgs"))).toEqual([]);
});

test("Google callbacks require the original one-time browser state", async ({ request }) => {
  const missing = await request.get("/api/auth/google/callback?code=unused", { maxRedirects: 0 });
  expect(missing.headers().location).toContain("reason=EXPIRED");
  const start = await request.get("/api/auth/google/start", { maxRedirects: 0 });
  const url = new URL(start.headers().location);
  expect(url.hostname).toBe("accounts.google.com");
  expect(url.searchParams.get("code_challenge_method")).toBe("S256");
  const callback = "/api/auth/google/callback?error=access_denied&state=" + url.searchParams.get("state");
  expect((await request.get(callback, { maxRedirects: 0 })).headers().location).toContain("CANCELLED");
  expect((await request.get(callback, { maxRedirects: 0 })).headers().location).toContain("EXPIRED");
});

test("trial playground displays balance, audio notice and access limits @mobile", async ({
  page,
  context,
}) => {
  await signIn(context);
  await mockApi(page, {
    "GET /v1/orgs/:id": {
      ...org,
      plan: "TRIAL",
      trial_seconds_left: 900,
      trial_seconds_limit: 900,
      trial_ends_at: new Date(Date.now() + 86400000).toISOString(),
    },
    "GET /v1/agent-templates/voices": [{ id: "default", name: "Katie", languages: ["en-IN"], samples: {} }],
  });
  await page.goto(`/orgs/${ORG_ID}/playground`);
  await expect(page.getByRole("heading", { name: "Playground" })).toBeVisible();
  await expect(page.getByText("Free credit: 15:00 of 15 minutes left")).toBeVisible();
  await expect(page.getByText(/transcript is saved/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Start test call" })).toBeEnabled();
});

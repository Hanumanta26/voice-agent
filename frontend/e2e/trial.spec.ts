import { expect, test } from "@playwright/test";
import { ORG_ID, me, mockApi, org, signIn } from "./mock-api";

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

for (const device of ["desktop", "@mobile"]) {
  test(`manage trial credit from the selected row ${device}`, async ({ page, context }) => {
    await signIn(context);
    const trial = {
      id: ORG_ID, name: "Riya", user: "riya@example.com", workspace: "Riya's trial",
      seconds_limit: 900, seconds_used: 0, status: "ACTIVE", created_at: new Date().toISOString(),
      calls: 0, google: true,
    };
    const seen = await mockApi(page, {
      "GET /v1/auth/me": { ...me, is_platform_admin: true },
      "GET /v1/admin/trials": () => ({
        trials: [trial], free_minutes: 15, free_days: 7, today_seconds: 0, cap_seconds: 3600,
        signups: 1, first_calls: 0, approvals: 0, demo_calls: 0,
      }),
      "POST /v1/admin/trials/:id": () => {
        trial.seconds_limit += 900;
        return {};
      },
    });
    await page.goto("/admin/trials");
    const manage = page.getByRole("button", { name: "Manage credit for riya@example.com" });
    await expect(manage).toBeVisible();
    if (device === "@mobile") {
      const bounds = await manage.boundingBox();
      expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    }
    await manage.click();
    const dialog = page.getByRole("dialog", { name: "Manage credit for Riya", exact: true });
    await dialog.getByRole("button", { name: "+15 min", exact: true }).click();
    await expect(dialog.getByText(/30 of 30 minutes left/)).toBeVisible();
    await dialog.getByRole("button", { name: "Block", exact: true }).click();
    await page.getByRole("dialog", { name: "Block Riya?" }).getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(manage).toBeFocused();
    const edit = page.getByRole("button", { name: "Edit sign-up credit" });
    await edit.click();
    const defaults = page.getByRole("dialog", { name: "Edit sign-up credit" });
    await defaults.getByLabel("Minutes", { exact: true }).fill("45");
    await defaults.getByRole("button", { name: "Cancel" }).click();
    await expect(edit).toBeFocused();
    await edit.click();
    await expect(defaults.getByLabel("Minutes", { exact: true })).toHaveValue("15");
    expect(seen.filter((request) => request.method === "POST")).toEqual([{
      method: "POST", path: `/v1/admin/trials/${ORG_ID}`,
      body: { action: "credit", seconds: 900, days: 0, reason: "Added 15 minutes" },
    }]);
  });
}

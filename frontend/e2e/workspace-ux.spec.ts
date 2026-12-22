import { expect, test } from "@playwright/test";
import { agent, AGENT_ID, CALL_ID, mockApi, org, ORG_ID, signIn } from "./mock-api";

test("voice samples play without an account and changing voice resets playback @mobile", async ({ page }) => {
  const requests = await mockApi(page);
  await page.goto("/");
  await page.getByLabel("Sample voice").selectOption({ label: "Siya · Hindi" });
  const player = page.locator("audio");
  await expect(player).toHaveAttribute("src", "/voices/siya-hi.wav");
  await page.getByRole("button", { name: "Play Siya sample" }).click();
  await expect.poll(() => player.evaluate((el: HTMLAudioElement) => el.currentTime)).toBeGreaterThan(0);
  await page.getByLabel("Sample voice").selectOption({ label: "Kabir · Hinglish" });
  await expect(page.getByRole("button", { name: "Play Kabir sample" })).toBeVisible();
  expect(await player.evaluate((el: HTMLAudioElement) => el.paused)).toBe(true);
  expect(requests).toHaveLength(0);
  expect(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth)).toBe(true);
});

test("inspect the demo chart and switch sections with the keyboard", async ({ page }) => {
  await page.goto("/demo");
  const chart = page.getByRole("slider", { name: "Inspect calls by day" });
  await chart.press("Home");
  await expect(chart).toHaveAttribute("aria-valuetext", /9 calls · 7 connected/);
  await page.getByRole("tab", { name: "Dashboard" }).press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Agents" })).toHaveAttribute("aria-selected", "true");
});

test("search agents and review one agent's history, then clear the filter", async ({ page, context }) => {
  await signIn(context);
  const now = new Date().toISOString();
  const second = agent({ id: "other", name: "Help desk", use_case: "support" });
  const call = { id: CALL_ID, agent_id: AGENT_ID, created_at: now, direction: "WEB", status: "COMPLETED", duration_s: 20 };
  await mockApi(page, {
    "GET /v1/orgs/:id/agents": [agent(), second],
    "GET /v1/orgs/:id/calls": [call, { ...call, id: "two", agent_id: second.id }],
  });
  await page.goto(`/orgs/${ORG_ID}/agents`);
  await page.getByLabel("Search agents").fill("help");
  await expect(page.getByRole("link", { name: "Test agent" })).toHaveAttribute("href", /playground\?agent=other/);
  await page.getByRole("link", { name: "Call history" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Help desk" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Lead qualifier" })).toHaveCount(0);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Lead qualifier" })).toBeVisible();
});

test("recording notice and transcript search by speaker @mobile", async ({ page, context }) => {
  await signIn(context);
  const now = new Date().toISOString();
  await mockApi(page, {
    "GET /v1/orgs/:id": { ...org, record_calls: true },
    "GET /v1/orgs/:id/calls/:id": {
      id: CALL_ID, agent_id: AGENT_ID, agent_name: "Support", created_at: now, started_at: now,
      direction: "WEB", status: "COMPLETED", analyzed_at: now, duration_s: 27, events: [],
      transcript: [{ role: "agent", text: "How can I help?", at: now }, { role: "user", text: "Book an appointment", at: now }],
    },
  });
  await page.goto(`/orgs/${ORG_ID}/playground`);
  await expect(page.getByText(/records both sides/)).toBeVisible();
  await page.goto(`/orgs/${ORG_ID}/calls/${CALL_ID}`);
  await page.getByLabel("Search transcript").fill("BOOK");
  await expect(page.getByText("Book an appointment")).toBeVisible();
  await page.getByLabel("Speaker", { exact: true }).selectOption("agent");
  await expect(page.getByText("No messages match these filters.")).toBeVisible();
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(page.getByText("How can I help?")).toBeVisible();
  expect(await page.evaluate(() => document.body.scrollWidth <= window.innerWidth)).toBe(true);
});

test("dashboard carries the selected agent and UTC day into phone history", async ({ page, context }) => {
  await signIn(context);
  const date = "2026-12-12";
  const call = { id: CALL_ID, agent_id: AGENT_ID, created_at: date + "T12:00:00Z", status:"COMPLETED", direction:"INBOUND", duration_s:30 };
  await mockApi(page, {
    "GET /v1/orgs/:id/calls/analytics/summary": {
      since: "2026-12-05T10:00:00Z", totals: { calls:1, connected:1, total_minutes:.5, avg_duration_s:30 },
      by_day: [{day:date, calls:1, connected:1}], outcomes: [], failures: [],
    },
    "GET /v1/orgs/:id/calls": [call, {...call, id:"browser", direction:"WEB"}, {...call, id:"previous", created_at:"2026-12-11T12:00:00Z"}],
  });
  await page.goto(`/orgs/${ORG_ID}`);
  await page.getByLabel("Reporting period").selectOption("7");
  const scoped = page.waitForRequest(r => r.url().includes("analytics/summary") && new URL(r.url()).searchParams.get("agent_id") === AGENT_ID);
  await page.getByLabel("Dashboard agent").selectOption(AGENT_ID);
  await scoped;
  await page.getByRole("button", {name:/Connect rate/}).click();
  await page.getByRole("slider", { name:"Inspect calls by day" }).press("End");
  await page.getByRole("link", {name:/Review calls on 12 Dec/}).click();
  await expect(page.getByLabel("Call date in UTC")).toHaveValue(date);
  await expect(page.getByRole("combobox",{name:"Agent",exact:true})).toHaveValue(AGENT_ID);
  await expect(page.getByRole("row").filter({hasText:"Lead qualifier"})).toHaveCount(1);
});

test("review adjacent calls, seek the recording and preserve search", async ({ page, context }) => {
  await signIn(context);
  const at = "2026-12-12T10:00:00Z";
  const call = { id:CALL_ID, agent_id:AGENT_ID, created_at:at, started_at:at, analyzed_at:at, status:"COMPLETED",
    direction:"OUTBOUND", duration_s:3, agent_name:"Lead qualifier", events:[],
    result:{ summary:"Confirmed a visit", recording_url:"/v1/fixture/recording" },
    transcript:[{role:"user", text:"Yes", at:"2026-12-12T10:00:01Z"}] };
  await mockApi(page, {
    "GET /v1/orgs/:id/calls":[call, {...call,id:"second"}],
    "GET /v1/orgs/:id/calls/:id":call,
    "GET /v1/orgs/:id/calls/second":{...call,id:"second"},
  });
  await page.route("**/api/backend/v1/fixture/recording", route => route.fulfill({path:"public/voices/siya-hi.wav",contentType:"audio/wav"}));
  await page.goto(`/orgs/${ORG_ID}/calls`);
  const search = page.getByLabel("Search by agent, number or call ID");
  await search.fill("lead");
  await page.getByRole("button",{name:"Lead qualifier"}).first().click();
  const dialog = page.getByRole("dialog",{name:"Review calls"});
  await dialog.getByLabel("Playback speed").selectOption("1.5");
  await dialog.getByRole("button",{name:"Play from 0:01"}).click();
  await expect.poll(() => dialog.locator("audio").evaluate((a:HTMLAudioElement) => a.currentTime)).toBeGreaterThanOrEqual(1);
  await dialog.getByRole("tab",{name:"Analysis"}).click();
  await expect(dialog.getByText("Confirmed a visit")).toBeVisible();
  await dialog.getByLabel("Next call").click();
  await expect(dialog.getByLabel("Open full call")).toHaveAttribute("href", /calls\/second$/);
  await dialog.getByLabel("Previous call").click();
  await expect(dialog.getByLabel("Open full call")).toHaveAttribute("href", new RegExp(CALL_ID + "$"));
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(search).toHaveValue("lead");
});

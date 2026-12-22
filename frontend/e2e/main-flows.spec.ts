import { expect, test } from "@playwright/test";

import { AGENT_ID, agent, CALL_ID, me, mockApi, org, ORG_ID, signIn, version } from "./mock-api";

test("a new trial workspace starts with agent setup and hides locked search results", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page, {
    "GET /v1/orgs/:id": { ...org, plan: "TRIAL" },
    "GET /v1/orgs/:id/agents": [],
  });
  await page.goto(`/orgs/${ORG_ID}`);
  await expect(page.getByRole("link", { name: "Create an agent" })).toHaveAttribute("href", `/orgs/${ORG_ID}/agents/new`);
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Knowledge" })).toHaveCount(0);
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("knowledge");
  await expect(page.getByRole("option")).toHaveCount(0);
  await expect(page.getByText(/Nothing matches/)).toBeVisible();
});

test("searches calls by agent and keeps the status within the mobile viewport @mobile", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page, {
    "GET /v1/orgs/:id/calls": [{
      id: CALL_ID, agent_id: AGENT_ID, created_at: new Date().toISOString(),
      direction: "OUTBOUND", status: "COMPLETED", to_number: "+919876543210", duration_s: 30,
    }],
  });
  await page.goto(`/orgs/${ORG_ID}/calls`);
  const call = page.getByRole("row").filter({ hasText: "Lead qualifier" });
  await expect(call).toBeVisible();
  expect(await call.evaluate((row) => row.getBoundingClientRect().right <= window.innerWidth)).toBe(true);
  const search = page.getByRole("textbox", { name: "Search by agent, number or call ID" });
  await search.fill("no matching agent");
  await expect(call).toHaveCount(0);
  await search.fill("lead qualifier");
  await expect(call).toBeVisible();
});

test("adds a phone number from the admin dialog", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "GET /v1/auth/me": { ...me, is_platform_admin: true },
    "POST /v1/admin/phone-numbers": { e164: "+912235346110" },
  });
  await page.goto("/admin/numbers");
  const open = page.getByRole("button", { name: "Add number", exact: true });
  await open.click();
  const dialog = page.getByRole("dialog", { name: "Add a number" });
  await dialog.getByLabel("Number", { exact: true }).fill("+91 22 3534 6110");
  await dialog.getByLabel("Label").fill("Support");
  await dialog.getByRole("button", { name: "Add number" }).click();
  await expect(dialog).toBeHidden();
  await expect(open).toBeFocused();
  expect(seen).toContainEqual({
    method: "POST", path: "/v1/admin/phone-numbers", body: { e164: "+912235346110", label: "Support" },
  });
});

test("pastes a document into the selected knowledge base @mobile", async ({ page, context }) => {
  await signIn(context);
  const kb = { id: "faq", name: "Customer FAQ", documents: [], embedding_model: "local" };
  const seen = await mockApi(page, {
    "GET /v1/orgs/:id/knowledge-bases": [kb],
    "POST /v1/orgs/:id/knowledge-bases/:id/text": {},
  });
  await page.goto(`/orgs/${ORG_ID}/knowledge`);
  await page.getByRole("button", { name: "Paste text instead" }).click();
  const dialog = page.getByRole("dialog", { name: "Add text" });
  await expect(dialog.getByText("Add a document to Customer FAQ.")).toBeVisible();
  await dialog.getByLabel("Title").fill("Opening hours");
  await dialog.getByLabel("Text", { exact: true }).fill("Weekdays from 9 to 6.");
  await dialog.getByRole("button", { name: "Add text" }).click();
  await expect(dialog).toBeHidden();
  expect(seen).toContainEqual({
    method: "POST", path: `/v1/orgs/${ORG_ID}/knowledge-bases/faq/text`,
    body: { title: "Opening hours", text: "Weekdays from 9 to 6." },
  });
});

test.describe("login", () => {
  test("signs in and lands on the organization dashboard", async ({ page }) => {
    await page.route("**/api/auth/login", (route) =>
      route.fulfill({
        json: { ok: true },
        headers: { "set-cookie": "vap_refresh=e2e; Path=/; HttpOnly; SameSite=Lax" },
      }),
    );
    await mockApi(page);

    await page.goto("/login");
    await page.getByLabel("Email").fill("owner@example.com");
    await page.getByLabel("Password", { exact: true }).fill("correct horse battery");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}$`));
    await expect(page.getByRole("heading", { level: 1, name: "Acme Homes" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Agents" })).toBeVisible();
  });

  test("shows the API's message when the password is wrong", async ({ page }) => {
    await page.route("**/api/auth/login", (route) =>
      route.fulfill({ status: 401, json: { detail: "Wrong email or password" } }),
    );
    await page.goto("/login");
    await page.getByLabel("Email").fill("owner@example.com");
    await page.getByLabel("Password", { exact: true }).fill("nope-nope");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page.getByRole("alert").filter({ hasText: "Wrong email or password" })).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);
  });
});

test("creates an agent from a template", async ({ page, context }) => {
  await signIn(context);
  const created = agent({ name: "Clinic booking", use_case: "appointment_booking" });
  const seen = await mockApi(page, {
    "GET /v1/orgs/:id/agents": [],
    "POST /v1/orgs/:id/agents": created,
    "GET /v1/orgs/:id/agents/:id": created,
  });

  await page.goto(`/orgs/${ORG_ID}/agents/new`);
  await page.getByRole("radio", { name: /Appointment booking/ }).click();
  const name = page.getByLabel("Name");
  await expect(name).toHaveValue("Appointment booking");
  await name.fill("Clinic booking");

  // Values typed on one tab survive switching to another.
  await page.getByRole("tab", { name: "Voice" }).click();
  await page.getByLabel("Language").selectOption("hi");
  await page.getByRole("tab", { name: "Prompt" }).click();
  await expect(page.getByLabel("Prompt")).toHaveValue(/book appointments/);

  await page.getByRole("button", { name: "Create agent" }).click();

  await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}/agents/${AGENT_ID}$`));
  const post = seen.find((r) => r.method === "POST" && r.path === `/v1/orgs/${ORG_ID}/agents`);
  expect(post?.body).toMatchObject({
    name: "Clinic booking",
    use_case: "appointment_booking",
    config: { mode: "PROMPT", language: "hi", first_message: "Hi! Shall we find you a time?" },
  });
});

test("an agent can leave a message when a machine answers", async ({ page, context }) => {
  await signIn(context);
  const created = agent({ name: "Reminder" });
  const seen = await mockApi(page, {
    "GET /v1/orgs/:id/agents": [],
    "POST /v1/orgs/:id/agents": created,
    "GET /v1/orgs/:id/agents/:id": created,
  });
  await page.goto(`/orgs/${ORG_ID}/agents/new`);
  await page.getByLabel("Name").fill("Reminder");
  await expect(page.getByLabel(/Detect voicemail/)).toBeChecked();
  await page.getByLabel("When a machine answers").selectOption("leave_message");
  await page.getByLabel("Message to leave").fill("Hi {name}, please call Acme back.");
  await page.getByRole("button", { name: "Create agent" }).click();

  await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}/agents/${AGENT_ID}$`));
  const post = seen.find((r) => r.method === "POST" && r.path === `/v1/orgs/${ORG_ID}/agents`);
  expect(post?.body).toMatchObject({
    config: { voicemail: { detect: true, action: "leave_message", message: "Hi {name}, please call Acme back." } },
  });
});

test("a required field on a hidden tab brings its tab back", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page);
  await page.goto(`/orgs/${ORG_ID}/agents/new`);
  await page.getByLabel("Prompt").fill("");
  await page.getByRole("tab", { name: "Voice" }).click();
  await page.getByLabel("Name").fill("Anything");
  await page.getByRole("button", { name: "Create agent" }).click();
  await expect(page.getByLabel("Prompt")).toBeVisible();
});

test("starts a browser test call; when it drops, the call is ended and logged", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "GET /v1/orgs/:id/agents/:id": agent({ current_version: version({ version: 3 }) }),
    // An address nothing listens on: the voice runtime cannot be reached, which ends the call like a hang-up does.
    "POST /v1/orgs/:id/agents/:id/test-call": {
      call_id: CALL_ID,
      room_name: "test-room",
      media_url: "ws://127.0.0.1:9/ws",
      token: "e2e-token",
    },
    "POST /v1/orgs/:id/calls/:id/hangup": { ok: true },
  });

  await page.goto(`/orgs/${ORG_ID}/agents/${AGENT_ID}`);
  await expect(page.getByText("v3 live")).toBeVisible();
  await page.getByRole("button", { name: "Start test call" }).click();

  const started = seen.find((r) => r.method === "POST" && r.path.endsWith(`/agents/${AGENT_ID}/test-call`));
  expect(started).toBeTruthy();

  // The runtime cannot be reached, so the call drops on its own; the page must still end it on the API and link to its log.
  await expect(page.getByRole("link", { name: "Open the transcript and summary" })).toHaveAttribute(
    "href",
    `/orgs/${ORG_ID}/calls/${CALL_ID}`,
    { timeout: 20_000 },
  );
  await expect.poll(() => seen.some((r) => r.method === "POST" && r.path.endsWith(`/calls/${CALL_ID}/hangup`))).toBe(true);
});

test("Ctrl+K jumps to a page", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page);
  await page.goto(`/orgs/${ORG_ID}`);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Homes" })).toBeVisible();

  await page.keyboard.press("Control+k");
  const search = page.getByRole("combobox", { name: "Search pages, agents and actions" });
  await expect(search).toBeFocused();
  await search.fill("knowl");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}/knowledge$`));
  await expect(page.getByRole("heading", { level: 1, name: "Knowledge" })).toBeVisible();
});

test("the mobile menu opens and navigates @mobile", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page);
  await page.goto(`/orgs/${ORG_ID}`);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Calls" }).click();
  await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}/calls$`));
  await expect(page.getByRole("dialog")).toBeHidden();
});

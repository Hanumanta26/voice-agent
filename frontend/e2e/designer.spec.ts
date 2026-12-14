import { expect, test } from "@playwright/test";
import { AGENT_ID, ORG_ID, agent, mockApi, signIn, version } from "./mock-api";

const design = {
  name: "Site visit booking",
  summary: "Calls website leads, asks budget and area, and books a site visit.",
  changes: [],
  questions: ["Which projects are open for visits?"],
  config: {
    ...version(),
    language: "multi",
    first_message: "Namaste {name}, main ABC Realty se bol rahi hoon.",
    prompt: "Role: You call people who asked about flats.",
    analysis_fields: [{ name: "visit_booked", description: "Was a visit booked?", type: "boolean", options: [] }],
    tools: [{ type: "end_call", name: "finish_conversation", description: "End the call after saying goodbye." }],
  },
};

test("describe an agent, answer its question, create it and land in the playground", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "POST /v1/orgs/:id/agent-designs": design,
    "POST /v1/orgs/:id/agents": agent({ name: "Site visit booking" }),
    "GET /v1/agent-templates/voices": [{ id: "default", name: "Katie", languages: ["en-IN", "multi"], samples: {} }],
  });
  await page.goto(`/orgs/${ORG_ID}/agents/new`);
  await page.getByRole("link", { name: /Create with AI/ }).click();
  await page.getByLabel("What should the agent do?").fill("Call our website leads and book site visits in Hinglish.");
  await page.getByRole("button", { name: "Design my agent" }).click();
  await expect(page.getByText("Namaste {name}, main ABC Realty se bol rahi hoon.")).toBeVisible();
  await expect(page.getByText("visit_booked")).toBeVisible();

  await page.getByLabel("Your answers").fill("Skyline Towers and Green Park");
  await page.getByRole("button", { name: "Design again" }).click();
  await expect.poll(() => seen.filter((r) => r.path.endsWith("/agent-designs")).length).toBe(2);
  expect(seen.filter((r) => r.path.endsWith("/agent-designs"))[1].body).toMatchObject({ answers: "Skyline Towers and Green Park" });

  await page.getByRole("button", { name: "Create and test it" }).click();
  await expect(page).toHaveURL(new RegExp(`/orgs/${ORG_ID}/playground\\?agent=${AGENT_ID}`));
  const created = seen.find((r) => r.method === "POST" && r.path === `/v1/orgs/${ORG_ID}/agents`)?.body;
  expect(created).toMatchObject({ name: "Site visit booking", config: { language: "multi" } });
});

test("change an agent by saying what to change, then save it as a new version", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "POST /v1/orgs/:id/agents/:id/redesign": { ...design, changes: ["Asks the budget first"], questions: [] },
    "PUT /v1/orgs/:id/agents/:id/config": version({ version: 2 }),
  });
  await page.goto(`/orgs/${ORG_ID}/agents/${AGENT_ID}`);
  await page.getByLabel("What to change").fill("Ask the budget first");
  await page.getByRole("button", { name: "Suggest changes" }).click();
  await expect(page.getByText("Asks the budget first")).toBeVisible();
  await page.getByRole("button", { name: /Save as version/ }).click();
  await expect.poll(() => seen.some((r) => r.method === "PUT" && r.path.endsWith("/config"))).toBe(true);
});

test("the playground tries an agent on speech-to-speech with another voice", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "GET /v1/agent-templates/voices": [{ id: "default", name: "Katie", languages: ["en-IN"], samples: {} }],
    "POST /v1/orgs/:id/agents/:id/test-call": {
      call_id: "33333333-3333-4333-8333-333333333333",
      room_name: "test-room",
      media_url: "ws://127.0.0.1:9/ws",
      token: "e2e-token",
    },
    "POST /v1/orgs/:id/calls/:id/hangup": { ok: true },
  });
  await page.goto(`/orgs/${ORG_ID}/playground`);
  await page.getByLabel("Voice engine").selectOption("realtime");
  await expect(page.getByText(/One OpenAI model hears and speaks/)).toBeVisible();
  await page.getByLabel("Speech-to-speech voice").selectOption("cedar");
  await page.getByRole("button", { name: "Start test call" }).click();
  await expect
    .poll(() => seen.find((r) => r.method === "POST" && r.path.endsWith("/test-call"))?.body)
    .toMatchObject({ engine: "realtime", realtime_voice: "cedar" });
});

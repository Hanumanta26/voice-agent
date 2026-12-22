import type { BrowserContext, Page, Route } from "@playwright/test";

import type { components } from "../src/lib/api/schema";

type S = components["schemas"];

export const ORG_ID = "11111111-1111-4111-8111-111111111111";
export const AGENT_ID = "22222222-2222-4222-8222-222222222222";
export const CALL_ID = "33333333-3333-4333-8333-333333333333";
const NOW = new Date().toISOString();

export const me: S["MeOut"] = {
  id: "44444444-4444-4444-8444-444444444444",
  email: "owner@example.com",
  full_name: "Asha Rao",
  avatar_url: "",
  is_platform_admin: false,
  must_change_password: false,
  has_password: true,
  verified_phone: "",
  memberships: [{ org: { plan: "CUSTOMER", needs_onboarding: false, id: ORG_ID, name: "Acme Homes", slug: "acme-homes" }, role: "OWNER" }],
};

export const org: S["OrgOut"] = {
  plan: "CUSTOMER",
  id: ORG_ID,
  name: "Acme Homes",
  slug: "acme-homes",
  status: "ACTIVE",
  concurrency_limit: 5,
  retention_days: 0,
  record_calls: false,
  trial_seconds_limit: 0,
  needs_onboarding: false,
  use_case: "",
  business_description: "",
  created_at: NOW,
};

export function version(overrides: Partial<S["AgentVersionOut"]> = {}): S["AgentVersionOut"] {
  return {
    id: "55555555-5555-4555-8555-555555555555",
    version: 1,
    mode: "PROMPT",
    prompt: "You are Priya, a friendly assistant for Acme Homes.",
    flow_graph: null,
    call_flow: "ivr_ai",
    first_message: "Hello! This is Priya from Acme Homes.",
    language: "en-IN",
    stt: { provider: "deepgram", model: "nova-3" },
    llm: { provider: "groq", model: "openai/gpt-oss-20b", temperature: 0.6 },
    tts: { provider: "cartesia", model: "sonic-3", voice: "f786b574-daa5-4673-aa0c-cbe3e8534c02" },
    engine: "pipeline",
    realtime: { provider: "openai", model: "gpt-realtime", voice: "marin" },
    voicemail: { detect: true, action: "hangup", message: "" },
    analysis_fields: [],
    kb_ids: [],
    tools: [],
    created_at: NOW,
    ...overrides,
  };
}

export function agent(overrides: Partial<S["AgentOut"]> = {}): S["AgentOut"] {
  return { id: AGENT_ID, name: "Lead qualifier", use_case: "sales_qualifier", created_at: NOW, current_version: version(), ...overrides };
}

export const templates: S["AgentTemplate"][] = [
  {
    id: "appointment_booking",
    name: "Appointment booking",
    use_case: "appointment_booking",
    description: "Books, moves or cancels an appointment.",
    config: {
      mode: "PROMPT",
      prompt: "You book appointments for <company>.",
      first_message: "Hi! Shall we find you a time?",
      call_flow: "ivr_ai",
      language: "en-IN",
      engine: "pipeline",
    },
  },
];

const analytics: S["AnalyticsOut"] = {
  since: NOW,
  totals: { calls: 0, connected: 0, connect_rate: 0, avg_duration_s: 0, total_minutes: 0, failed: 0 },
  outcomes: [],
  by_day: [],
  failures: [],
};

type Handler = (route: Route, body: unknown) => unknown;

/**
 * Answers every /api/backend request from `handlers` ("METHOD /v1/path", with :id for one path segment), or with the
 * defaults below. Returns the list of requests seen, so tests can check what the page sent.
 */
export async function mockApi(page: Page, handlers: Record<string, Handler | unknown> = {}) {
  const seen: { method: string; path: string; body: unknown }[] = [];
  const defaults: Record<string, Handler | unknown> = {
    "GET /v1/auth/me": me,
    "GET /v1/admin/live-calls": { calls: [] },
    "GET /v1/orgs/:id": org,
    "GET /v1/orgs/:id/calls/analytics/summary": analytics,
    "GET /v1/orgs/:id/calls": [],
    "GET /v1/orgs/:id/agents": [agent()],
    "GET /v1/orgs/:id/agents/:id": agent(),
    "GET /v1/orgs/:id/agents/:id/versions": [version()],
    "GET /v1/orgs/:id/knowledge-bases": [],
    "GET /v1/agent-templates": templates,
  };
  const table = Object.entries({ ...defaults, ...handlers }).map(([key, value]) => {
    const [method, pattern] = key.split(" ");
    const re = new RegExp(`^${pattern.replaceAll(":id", "[^/]+")}$`);
    return { method, re, value };
  });

  await page.route("**/api/backend/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api\/backend/, "");
    const body = request.postDataJSON?.() ?? null;
    seen.push({ method: request.method(), path, body });
    const hit = table.find((h) => h.method === request.method() && h.re.test(path));
    if (!hit) {
      // Lists default to empty; anything else unexpected is a clear 404 in the test output.
      return request.method() === "GET"
        ? route.fulfill({ json: [] })
        : route.fulfill({ status: 404, json: { detail: `No mock for ${request.method()} ${path}` } });
    }
    const value = typeof hit.value === "function" ? await (hit.value as Handler)(route, body) : hit.value;
    if (value === undefined) return; // the handler answered the route itself
    return route.fulfill({ status: request.method() === "POST" ? 201 : 200, json: value });
  });
  return seen;
}

/** The proxy only checks that the session cookie exists; the API itself is mocked. */
export async function signIn(context: BrowserContext) {
  await context.addCookies([{ name: "vap_refresh", value: "e2e", domain: "localhost", path: "/" }]);
}

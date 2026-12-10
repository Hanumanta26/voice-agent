import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

// Typed client generated from FastAPI's OpenAPI spec (npm run gen:api).
// All calls go through our own /api/backend route, which adds the auth token.
export const api = createClient<paths>({ baseUrl: "/api/backend", fetch: fetchWithTimeout });

// A little longer than the /api/backend route's own 90 s limit, so its clearer answer normally arrives first.
const BROWSER_TIMEOUT_MS = 100_000;

/**
 * fetch that always ends: if this web server is down or hangs, the call fails with a readable message (in FastAPI's
 * error shape, so errorMessage shows it) instead of leaving the page on "Loading…" or showing "Failed to fetch".
 */
async function fetchWithTimeout(request: Request): Promise<Response> {
  try {
    return await fetch(request, { signal: AbortSignal.any([request.signal, AbortSignal.timeout(BROWSER_TIMEOUT_MS)]) });
  } catch (err) {
    // Cancelled on purpose (the page went away, or the query was replaced): let the caller see the abort.
    if (request.signal.aborted) throw err;
    const timedOut = err instanceof DOMException && err.name === "TimeoutError";
    const detail = timedOut ? "The server took too long to answer. Try again." : "Can't reach the server. Check your connection and try again.";
    return Response.json({ detail }, { status: timedOut ? 504 : 503 });
  }
}

export type Schemas = components["schemas"];
export type Me = Schemas["MeOut"];
export type Org = Schemas["OrgOut"];
export type Member = Schemas["MemberOut"];
export type ApiKey = Schemas["ApiKeyOut"];
export type AuditLog = Schemas["AuditLogOut"];
export type Role = Schemas["Role"];

export const ROLES: Role[] = ["OWNER", "ADMIN", "BUILDER", "CAMPAIGN_MANAGER", "DEVELOPER", "VIEWER"];

/** Turn a FastAPI error body into one readable line. */
export function errorMessage(error: unknown): string {
  if (!error || typeof error !== "object") return "Something went wrong";
  const detail = (error as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`)
      .join("; ");
  }
  return "Something went wrong";
}

/** Unwrap an openapi-fetch result or throw a readable Error (for TanStack Query). */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw new Error(errorMessage(result.error));
  }
  return result.data as T;
}

export type Agent = Schemas["AgentOut"];
export type AgentVersion = Schemas["AgentVersionOut"];
export type AgentTemplate = Schemas["AgentTemplate"];
export type AgentConfig =Schemas["AgentConfig"];
export type Call = Schemas["CallOut"];
export type CallDetail = Schemas["CallDetail"];
export type CallStatus = Schemas["CallStatus"];
export type PhoneNumber = Schemas["PhoneNumberOut"];

export const LANGUAGES: { value: AgentConfig["language"]; label: string }[] = [
  { value: "en-IN", label: "English (India)" },
  { value: "en-US", label: "English (US)" },
  { value: "hi", label: "Hindi" },
  { value: "multi", label: "Hinglish (mixed Hindi + English)" },
];

export const ENGINES: { value: AgentConfig["engine"]; label: string; hint: string }[] = [
  { value: "pipeline", label: "Standard", hint: "Separate hearing, thinking and speaking. Indian voices, lowest cost." },
  { value: "realtime", label: "Speech-to-speech", hint: "One OpenAI model hears and speaks. Most natural tone; costs more." },
];

export const REALTIME_VOICES: { value: Schemas["RealtimeConfig"]["voice"]; label: string }[] = [
  { value: "marin", label: "Marin (female)" },
  { value: "cedar", label: "Cedar (male)" },
  { value: "coral", label: "Coral (female)" },
  { value: "ash", label: "Ash (male)" },
];

export type KnowledgeBase = Schemas["KbOut"];
export type Campaign = Schemas["CampaignOut"];
export type Contact = Schemas["ContactOut"];

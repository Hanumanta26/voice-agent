import "server-only";
import { API_URL } from "./session";
import type { Schemas } from "@/lib/api/client";

export type Catalog = { templates: Schemas["AgentTemplate"][]; voices: Schemas["Voice"][] };

async function load<T>(path: string): Promise<T[]> {
  try {
    const res = await fetch(`${API_URL}${path}`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (res.ok) return await res.json();
  } catch {
    /* The tour still shows the sample dashboard when the API is down. */
  }
  return [];
}

// Starter agents and voices are public, so visitors can look around before signing up.
export async function publicCatalog(): Promise<Catalog> {
  const [templates, voices] = await Promise.all([
    load<Schemas["AgentTemplate"]>("/v1/agent-templates"),
    load<Schemas["Voice"]>("/v1/agent-templates/voices"),
  ]);
  return { templates, voices };
}

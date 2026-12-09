import { API_URL } from "./session";
import type { Schemas } from "@/lib/api/client";

export async function publicOptions(): Promise<Schemas["PublicOptions"]> {
  try {
    const res = await fetch(`${API_URL}/v1/public/options`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) return await res.json();
  } catch {
    /* Password login and sample data remain available during a service outage. */
  }
  return { signup: false, demo: false, site_key: "", agents: [], google_client_id: "", google_redirect_url: "", trial_minutes: 0 };
}

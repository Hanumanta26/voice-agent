import "server-only";

// The browser never sees the JWTs: they live in httpOnly cookies, and every API call
// goes through the /api/backend route handler, which attaches the access token.

export const ACCESS_COOKIE = "vap_access";
export const REFRESH_COOKIE = "vap_refresh";

export const API_URL = process.env.API_URL ?? "http://localhost:8000";

const secure = process.env.NODE_ENV === "production";

export const accessCookieOptions = {
  httpOnly: true,
  secure,
  sameSite: "lax" as const,
  path: "/",
  maxAge: 60 * 15,
};

export const refreshCookieOptions = {
  ...accessCookieOptions,
  maxAge: 60 * 60 * 24 * 7,
};

export type TokenPair = { access_token: string; refresh_token: string };

export async function refreshTokens(refreshToken: string): Promise<TokenPair | null> {
  const res = await fetch(`${API_URL}/v1/auth/refresh`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
    cache: "no-store",
  });
  return res.ok ? ((await res.json()) as TokenPair) : null;
}

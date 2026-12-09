import "server-only";
import { NextResponse } from "next/server";
import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  accessCookieOptions,
  refreshCookieOptions,
  type TokenPair,
} from "./session";
import { publicOptions } from "./public-options";

export const flowCookie = "vap_google_flow";
export const linkCookie = "vap_google_link";
export const googleCookieOptions = { ...accessCookieOptions, maxAge: 600, path: "/api/auth/google" };

export type GoogleClient = { clientId: string; redirect: string };

// The API holds the Google settings; frontend env vars only override them (for example a different public URL).
// Reading them from the API keeps one source of truth, so the redirect URL sent to Google always matches the one
// the API uses to exchange the code.
export async function googleClient(): Promise<GoogleClient | null> {
  const options = await publicOptions();
  const clientId = process.env.GOOGLE_CLIENT_ID || options.google_client_id;
  const redirect = process.env.GOOGLE_REDIRECT_URL || options.google_redirect_url;
  return clientId && redirect ? { clientId, redirect } : null;
}

export async function appOrigin(request: Request): Promise<string> {
  const google = await googleClient();
  return new URL(google?.redirect || request.url).origin;
}

export function finishGoogle(response: NextResponse, tokens: TokenPair) {
  response.cookies.set(ACCESS_COOKIE, tokens.access_token, accessCookieOptions);
  response.cookies.set(REFRESH_COOKIE, tokens.refresh_token, refreshCookieOptions);
  return response;
}

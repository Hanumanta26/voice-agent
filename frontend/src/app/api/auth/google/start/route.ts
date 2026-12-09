import { createHash, randomBytes } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { flowCookie, googleClient, googleCookieOptions } from "@/lib/server/google";

export async function GET(request: NextRequest) {
  const google = await googleClient();
  if (!google) return NextResponse.redirect(new URL("/login?reason=GOOGLE_UNAVAILABLE", request.url));
  const { clientId: client, redirect } = google;
  const state = randomBytes(32).toString("base64url");
  const nonce = randomBytes(32).toString("base64url");
  const verifier = randomBytes(48).toString("base64url");
  const target = new URL("https://accounts.google.com/o/oauth2/v2/auth");
  target.search = new URLSearchParams({
    client_id: client,
    redirect_uri: redirect,
    response_type: "code",
    scope: "openid email profile",
    state,
    nonce,
    code_challenge: createHash("sha256").update(verifier).digest("base64url"),
    code_challenge_method: "S256",
    prompt: "select_account",
  }).toString();
  const response = NextResponse.redirect(target);
  response.cookies.set(
    flowCookie,
    JSON.stringify({ state, nonce, verifier, expires: Date.now() + 600_000 }),
    googleCookieOptions,
  );
  response.headers.set("cache-control", "no-store");
  return response;
}

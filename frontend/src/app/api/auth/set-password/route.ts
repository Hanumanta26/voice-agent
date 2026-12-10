import type { NextRequest } from "next/server";

import { forwardPasswordUpdate } from "@/lib/server/password-route";

// A Google-only account adds a password, so it can also sign in with email.
export async function POST(request: NextRequest) {
  return forwardPasswordUpdate(request, "/v1/auth/set-password");
}

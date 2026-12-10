import type { NextRequest } from "next/server";

import { forwardPasswordUpdate } from "@/lib/server/password-route";

export async function POST(request: NextRequest) {
  return forwardPasswordUpdate(request, "/v1/auth/change-password");
}

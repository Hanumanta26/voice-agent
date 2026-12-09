import { NextRequest, NextResponse } from "next/server";
import { API_URL, clientHeaders } from "@/lib/server/session";

export async function POST(request: NextRequest) {
  const visitor = request.cookies.get("vap_demo")?.value;
  const result = await fetch(`${API_URL}/v1/public/demo-calls`, {
    method: "POST",
    cache: "no-store",
    headers: {
      ...clientHeaders(request),
      "content-type": "application/json",
      ...(visitor ? { cookie: "vap_demo=" + encodeURIComponent(visitor) } : {}),
    },
    body: await request.text(),
  });
  const response = new NextResponse(result.body, {
    status: result.status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
  const cookie = result.headers.get("set-cookie");
  if (cookie) response.headers.set("set-cookie", cookie);
  return response;
}

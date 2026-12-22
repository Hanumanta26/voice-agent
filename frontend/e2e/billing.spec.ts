import { expect, test } from "@playwright/test";

import { me, mockApi, ORG_ID, signIn } from "./mock-api";

const PRICES = { phone_minute_paise: 100, ai_minute_paise: 50, number_month_paise: 50000, pulse_s: 60 };

test("a customer sees the balance, what calls cost, and each charge", async ({ page, context }) => {
  await signIn(context);
  await mockApi(page, {
    "GET /v1/orgs/:id/billing": {
      plan: "CUSTOMER",
      pays: true,
      balance_paise: 70000,
      prices: PRICES,
      default_number_id: null,
      transactions: [
        { id: "t1", kind: "CALL", amount_paise: -300, balance_after_paise: 70000, call_id: null, note: "outbound call, 2 min, our line", created_at: new Date().toISOString() },
        { id: "t2", kind: "TOPUP", amount_paise: 70300, balance_after_paise: 70300, call_id: null, note: "UPI 123", created_at: new Date().toISOString() },
      ],
    },
  });
  await page.goto(`/orgs/${ORG_ID}/billing`);
  await expect(page.getByText("₹700.00").first()).toBeVisible();
  await expect(page.getByText("About 466 minutes of calls on our line.")).toBeVisible();
  await expect(page.getByText("₹1.50 / min")).toBeVisible(); // our line: phone + AI
  await expect(page.getByRole("row").filter({ hasText: "UPI 123" })).toContainText("+₹703.00");
});

test("a customer connects their own SIP line", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "GET /v1/orgs/:id/billing": { plan: "CUSTOMER", pays: true, balance_paise: 0, prices: PRICES, default_number_id: null, transactions: [] },
    "GET /v1/orgs/:id/phone-numbers": [],
    "GET /v1/orgs/:id/sip-trunks": [],
    "POST /v1/orgs/:id/sip-trunks": {
      id: "tr1", kind: "CUSTOMER", name: "Exotel", status: "ACTIVE", last_error: "", host: "sip.exotel.com", port: 5060,
      transport: "udp", auth_mode: "password", username: "acme", has_password: true, registration: true,
      number_format: "e164", max_channels: 2, provisioned_at: null, created_at: new Date().toISOString(),
    },
  });
  await page.goto(`/orgs/${ORG_ID}/numbers`);
  await page.getByRole("button", { name: "Connect a line" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Exotel");
  await page.getByLabel("SIP server").fill("sip.exotel.com");
  await page.getByLabel("Username").fill("acme");
  await page.getByLabel("Password").fill("secret-pass");
  await page.getByLabel("Your numbers on this line").fill("+918061234567, +918061234568");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect
    .poll(() => seen.find((r) => r.method === "POST" && r.path.endsWith("/sip-trunks"))?.body)
    .toMatchObject({
      host: "sip.exotel.com",
      username: "acme",
      password: "secret-pass",
      registration: true,
      numbers: ["+918061234567", "+918061234568"],
    });
});

test("a platform admin sets the prices", async ({ page, context }) => {
  await signIn(context);
  const seen = await mockApi(page, {
    "GET /v1/auth/me": { ...me, is_platform_admin: true },
    "GET /v1/admin/rates": { ...PRICES, phone_minute_paise: 0, carrier_minute_paise: 0 },
    "PUT /v1/admin/rates": { ...PRICES, carrier_minute_paise: 40 },
  });
  await page.goto("/admin/billing");
  await expect(page.getByText("Calls on our line are free right now")).toBeVisible();
  await page.getByLabel("Our phone line, per minute (₹)").fill("1");
  await page.getByLabel("What Jio charges us, per minute (₹)").fill("0.40");
  await page.getByRole("button", { name: "Save prices" }).click();
  await expect
    .poll(() => seen.find((r) => r.method === "PUT" && r.path === "/v1/admin/rates")?.body)
    .toMatchObject({ phone_minute_paise: 100, carrier_minute_paise: 40, ai_minute_paise: 50, pulse_s: 60 });
});

"use client";

import { CircleDashed, ReceiptText } from "lucide-react";
import Link from "next/link";

import { PageHeader } from "@/components/shell/app-shell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const SECTIONS = [
  {
    title: "Plans",
    items: ["Monthly fee, included minutes, overage price per minute", "Concurrent calls and numbers per plan", "Features per plan (campaigns, API, outbound)"],
  },
  {
    title: "Subscriptions & wallets",
    items: ["Trial → active → past due → suspended", "Prepaid wallet with automatic top-up", "Usage checked before every call starts"],
  },
  {
    title: "Invoices & payments",
    items: ["GST invoices (PDF), numbered per financial year", "Razorpay: cards, UPI, UPI Autopay", "Dunning: reminders, grace period, suspension"],
  },
  {
    title: "Revenue & margin",
    items: ["MRR, ARR, churn, trial conversion", "Revenue against provider cost per minute", "Organizations with thin or negative margin"],
  },
];

const DECISIONS = [
  "Prepaid wallet, postpaid invoices, or both at launch",
  "Plan prices, included minutes and overage rates",
  "Payment gateway: Razorpay only, or Stripe as well",
  "Whether browser test calls use included minutes",
  "Our GSTIN, SAC code and invoice number format",
];

/** Subscription billing arrives in the next phase; this page shows what is coming and what it waits on. */
export default function BillingPage() {
  return (
    <>
      <PageHeader
        title="Billing"
        description="Subscription billing is the next phase. Until then, provider cost per organization is on each organization's page."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="grid gap-4 sm:grid-cols-2">
          {SECTIONS.map((s) => (
            <Card key={s.title}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 font-heading text-base">
                  <ReceiptText className="size-4 text-primary" />
                  {s.title}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-1.5 text-sm text-muted-foreground">
                  {s.items.map((i) => (
                    <li key={i} className="flex gap-2">
                      <CircleDashed className="mt-0.5 size-3.5 shrink-0" />
                      {i}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ))}
        </div>
        <Card className="h-fit border-warning/30 bg-warning/[0.05]">
          <CardHeader>
            <CardTitle className="font-heading text-base">Waiting on decisions</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="list-decimal space-y-1.5 pl-5 text-sm">
              {DECISIONS.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ol>
            <p className="mt-4 text-xs text-muted-foreground">
              Details in <span className="font-mono">superadmin_plan.md</span>, section 10. Cost per organization today:{" "}
              <Link href="/admin/orgs" className="text-primary hover:underline">
                Organizations
              </Link>
              .
            </p>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

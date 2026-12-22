"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleDashed, ReceiptText } from "lucide-react";
import Link from "next/link";
import { type FormEvent } from "react";
import { toast } from "sonner";

import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap, type Schemas } from "@/lib/api/client";
import { inr } from "@/lib/format";
import { useAdminRates } from "@/lib/queries/billing";
import { qk } from "@/lib/queries/keys";

const NEXT = [
  "Online top-ups (Razorpay: UPI, cards)",
  "GST invoices (PDF), numbered per financial year",
  "Low-balance emails and automatic top-up",
  "Plans with included minutes",
];

const FIELDS: { key: keyof Schemas["AdminRatesIn"]; label: string; hint: string; rupees: boolean }[] = [
  { key: "phone_minute_paise", label: "Our phone line, per minute (₹)", hint: "Outbound calls on our Jio line", rupees: true },
  { key: "ai_minute_paise", label: "AI, per minute (₹)", hint: "Every answered call, any line, browser calls too", rupees: true },
  { key: "number_month_paise", label: "One of our numbers, per month (₹)", hint: "Charged every 30 days", rupees: true },
  { key: "pulse_s", label: "Billing step (seconds)", hint: "60 = each started minute is a full minute", rupees: false },
  { key: "carrier_minute_paise", label: "What Jio charges us, per minute (₹)", hint: "Only you see this: for the margin", rupees: true },
];

/** The price list customers pay from their prepaid balance. Top-ups are recorded on each organization's page. */
export default function BillingPage() {
  const qc = useQueryClient();
  const { data: rates, isLoading, error, refetch } = useAdminRates();

  const save = useMutation({
    mutationFn: async (body: Schemas["AdminRatesIn"]) => unwrap(await api.PUT("/v1/admin/rates", { body })),
    onSuccess: () => {
      toast.success("Prices saved. They apply to calls that start from now on.");
      void qc.invalidateQueries({ queryKey: qk.admin.all });
    },
    onError: (e) => toast.error(e.message),
  });

  function onSave(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: Schemas["AdminRatesIn"] = {};
    for (const field of FIELDS) {
      const raw = String(f.get(field.key) ?? "").trim();
      const value = raw === "" ? null : field.rupees ? Math.round(Number(raw) * 100) : Math.round(Number(raw));
      body[field.key] = value;
    }
    save.mutate(body);
  }

  if (error) return <LoadError title="Could not load prices" retry={() => void refetch()} />;

  const margin = rates ? rates.phone_minute_paise - rates.carrier_minute_paise : 0;

  return (
    <>
      <PageHeader
        title="Billing"
        description="Customers pay for calls from a prepaid balance. Record a payment on the organization's page."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="font-heading text-base">Prices</CardTitle>
            <CardDescription>
              Customers on their own SIP line pay only the AI price. Trial workspaces use free minutes.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {isLoading || !rates ? (
              <Skeleton className="h-64 rounded-xl" />
            ) : (
              <form onSubmit={onSave} className="grid gap-4 sm:grid-cols-2">
                {rates.phone_minute_paise === 0 && (
                  <Alert className="sm:col-span-2">
                    <AlertTitle>Calls on our line are free right now</AlertTitle>
                    <AlertDescription>
                      Set the per-minute price from the Jio bill: every call on our line costs us money.
                    </AlertDescription>
                  </Alert>
                )}
                {FIELDS.map((field) => (
                  <div key={field.key} className="space-y-1">
                    <Label htmlFor={field.key}>{field.label}</Label>
                    <Input
                      id={field.key}
                      name={field.key}
                      type="number"
                      min={field.rupees ? 0 : 1}
                      max={field.rupees ? undefined : 60}
                      step={field.rupees ? "0.01" : "1"}
                      defaultValue={field.rupees ? rates[field.key] / 100 : rates[field.key]}
                    />
                    <p className="text-xs text-muted-foreground">{field.hint}</p>
                  </div>
                ))}
                <div className="flex items-center justify-between gap-4 sm:col-span-2">
                  <p className="text-sm text-muted-foreground">
                    Margin on our line: <span className="font-medium text-foreground">{inr(margin)}</span> a minute,
                    plus AI.
                  </p>
                  <Button type="submit" disabled={save.isPending}>
                    Save prices
                  </Button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 font-heading text-base">
              <ReceiptText className="size-4 text-primary" /> Coming next
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1.5 text-sm text-muted-foreground">
              {NEXT.map((i) => (
                <li key={i} className="flex gap-2">
                  <CircleDashed className="mt-0.5 size-3.5 shrink-0" />
                  {i}
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-muted-foreground">
              Balances and top-ups:{" "}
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

"use client";

import { Gift, Wallet } from "lucide-react";
import Link from "next/link";

import { LoadError, PageHeader } from "@/components/shell/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { TimeAgo } from "@/components/ui/time-ago";
import { inr } from "@/lib/format";
import { useOrgId } from "@/lib/hooks";
import { useBilling } from "@/lib/queries/billing";
import { cn } from "@/lib/utils";

const KIND_LABEL: Record<string, string> = {
  TOPUP: "Credit added",
  CALL: "Call",
  NUMBER_RENT: "Number rent",
  ADJUSTMENT: "Adjustment",
};

/** The org's prepaid balance, what each kind of call costs, and every charge and top-up. */
export default function BillingPage() {
  const orgId = useOrgId()!;
  const { data: bill, isLoading, error, refetch } = useBilling(orgId);

  if (error) return <LoadError title="Could not load billing" retry={() => void refetch()} />;

  const p = bill?.prices;
  const pulse = p && p.pulse_s === 60 ? "every started minute" : p ? `every ${p.pulse_s} seconds` : "";
  const ourLine = p ? p.phone_minute_paise + p.ai_minute_paise : 0;

  return (
    <>
      <PageHeader
        title="Billing"
        description="Calls are paid from your prepaid balance. Calls on your own SIP line carry no phone charges from us."
      />
      {isLoading || !bill || !p ? (
        <div className="grid gap-4 md:grid-cols-3">
          <Skeleton className="h-36 rounded-xl" />
          <Skeleton className="h-36 rounded-xl md:col-span-2" />
        </div>
      ) : (
        <div className="space-y-6">
          {!bill.pays && (
            <Alert>
              <Gift />
              <AlertTitle>Your trial calls are on us</AlertTitle>
              <AlertDescription>
                Trial and demo workspaces use their free minutes, not a balance. Prices below apply once your workspace
                is upgraded.
              </AlertDescription>
            </Alert>
          )}
          <div className="grid gap-4 md:grid-cols-3">
            <Card>
              <CardHeader>
                <CardDescription className="flex items-center gap-2">
                  <Wallet className="size-4" /> Balance
                </CardDescription>
                <CardTitle
                  className={cn(
                    "font-heading text-3xl tabular-nums",
                    bill.pays && bill.balance_paise <= 0 && "text-destructive",
                  )}
                >
                  {inr(bill.balance_paise)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">
                {bill.pays && ourLine > 0 && bill.balance_paise > 0 && (
                  <p>About {Math.floor(bill.balance_paise / ourLine)} minutes of calls on our line.</p>
                )}
                {bill.pays && bill.balance_paise <= 0 && <p>Add credit to place calls. Contact us to top up.</p>}
                {!bill.pays && <p>Not used during the trial.</p>}
              </CardContent>
            </Card>
            <Card className="md:col-span-2">
              <CardHeader>
                <CardTitle className="font-heading text-base">What calls cost</CardTitle>
                <CardDescription>Charged {pulse}, only for calls that were answered.</CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="grid gap-3 text-sm sm:grid-cols-2">
                  <Price label="Calls on our phone line" value={`${inr(ourLine)} / min`}>
                    {inr(p.phone_minute_paise)} phone line + {inr(p.ai_minute_paise)} AI
                  </Price>
                  <Price label="Calls on your own SIP line" value={`${inr(p.ai_minute_paise)} / min`}>
                    AI only.{" "}
                    <Link href={`/orgs/${orgId}/numbers`} className="text-primary hover:underline">
                      Connect your line
                    </Link>
                  </Price>
                  <Price label="Browser test calls and incoming calls" value={`${inr(p.ai_minute_paise)} / min`}>
                    AI only
                  </Price>
                  <Price label="One of our numbers" value={`${inr(p.number_month_paise)} / month`}>
                    Charged in advance every 30 days
                  </Price>
                </dl>
              </CardContent>
            </Card>
          </div>

          <Card className="overflow-hidden p-0">
            <CardHeader className="px-4 pt-4">
              <CardTitle className="font-heading text-base">Charges and credit</CardTitle>
            </CardHeader>
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40 hover:bg-muted/40">
                  <TableHead className="pl-4">When</TableHead>
                  <TableHead>What</TableHead>
                  <TableHead>Details</TableHead>
                  <TableHead className="text-right">Amount</TableHead>
                  <TableHead className="pr-4 text-right">Balance</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {bill.transactions.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={5} className="py-8 text-center text-sm text-muted-foreground">
                      No charges yet.
                    </TableCell>
                  </TableRow>
                )}
                {bill.transactions.map((t) => (
                  <TableRow key={t.id}>
                    <TableCell className="pl-4 text-muted-foreground">
                      <TimeAgo date={t.created_at} />
                    </TableCell>
                    <TableCell>{KIND_LABEL[t.kind] ?? t.kind}</TableCell>
                    <TableCell className="max-w-80 truncate text-muted-foreground">
                      {t.call_id ? (
                        <Link href={`/orgs/${orgId}/calls/${t.call_id}`} className="hover:text-primary hover:underline">
                          {t.note || "Call"}
                        </Link>
                      ) : (
                        t.note || "—"
                      )}
                    </TableCell>
                    <TableCell
                      className={cn("text-right tabular-nums", t.amount_paise > 0 ? "text-success" : "text-foreground")}
                    >
                      {t.amount_paise > 0 ? "+" : ""}
                      {inr(t.amount_paise)}
                    </TableCell>
                    <TableCell className="pr-4 text-right tabular-nums text-muted-foreground">
                      {inr(t.balance_after_paise)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
        </div>
      )}
    </>
  );
}

function Price({ label, value, children }: { label: string; value: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border p-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="mt-1 font-heading text-lg font-semibold tabular-nums">{value}</dd>
      <dd className="text-xs text-muted-foreground">{children}</dd>
    </div>
  );
}

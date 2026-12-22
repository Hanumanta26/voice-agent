"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { selectClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TimeAgo } from "@/components/ui/time-ago";
import { api, unwrap } from "@/lib/api/client";
import { inr } from "@/lib/format";
import { useAdminOrgBilling } from "@/lib/queries/billing";
import { qk } from "@/lib/queries/keys";
import { cn } from "@/lib/utils";

/** Platform admins: an org's prepaid balance, recording a payment or correction, and its recent charges. */
export function OrgBalance({ orgId }: { orgId: string }) {
  const qc = useQueryClient();
  const { data: bill } = useAdminOrgBilling(orgId);

  const credit = useMutation({
    mutationFn: async (body: { amount_paise: number; kind: "TOPUP" | "ADJUSTMENT"; note: string }) =>
      unwrap(await api.POST("/v1/admin/orgs/{org_id}/credit", { params: { path: { org_id: orgId } }, body })),
    onSuccess: (b) => {
      toast.success(`Balance is now ${inr(b.balance_paise)}`);
      void qc.invalidateQueries({ queryKey: qk.admin.all });
      void qc.invalidateQueries({ queryKey: qk.billing.detail(orgId) });
    },
    onError: (e) => toast.error(e.message),
  });

  function onCredit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const rupees = Number(f.get("amount"));
    if (!rupees) return;
    credit.mutate(
      {
        amount_paise: Math.round(rupees * 100),
        kind: f.get("kind") === "ADJUSTMENT" ? "ADJUSTMENT" : "TOPUP",
        note: String(f.get("note") ?? ""),
      },
      { onSuccess: () => form.reset() },
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardDescription>Prepaid balance</CardDescription>
        <CardTitle className={cn("font-heading text-2xl tabular-nums", bill && bill.balance_paise <= 0 && "text-destructive")}>
          {bill ? inr(bill.balance_paise) : "…"}
        </CardTitle>
        {bill && !bill.pays && <CardDescription>A {bill.plan.toLowerCase()} workspace: it uses free minutes.</CardDescription>}
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={onCredit} className="grid gap-3 sm:grid-cols-[8rem_9rem_1fr_auto] sm:items-end">
          <div className="space-y-1">
            <Label htmlFor="credit-amount">Amount (₹)</Label>
            <Input id="credit-amount" name="amount" type="number" step="0.01" required placeholder="5000" />
          </div>
          <div className="space-y-1">
            <Label htmlFor="credit-kind">Type</Label>
            <select id="credit-kind" name="kind" className={selectClass} defaultValue="TOPUP">
              <option value="TOPUP">Payment</option>
              <option value="ADJUSTMENT">Correction (±)</option>
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="credit-note">Note</Label>
            <Input id="credit-note" name="note" maxLength={300} placeholder="UPI ref, invoice number..." />
          </div>
          <Button type="submit" disabled={credit.isPending}>
            Record
          </Button>
        </form>
        <ul className="divide-y text-sm">
          {bill?.transactions.slice(0, 8).map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 py-2">
              <span className="truncate text-muted-foreground">
                <TimeAgo date={t.created_at} /> · {t.note || t.kind.toLowerCase()}
              </span>
              <span className={cn("tabular-nums", t.amount_paise > 0 && "text-success")}>
                {t.amount_paise > 0 ? "+" : ""}
                {inr(t.amount_paise)}
              </span>
            </li>
          ))}
          {bill?.transactions.length === 0 && <li className="py-2 text-muted-foreground">No charges or payments yet.</li>}
        </ul>
      </CardContent>
    </Card>
  );
}

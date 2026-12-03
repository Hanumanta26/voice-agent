"use client";

import { useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api/client";
import { logout, useMe } from "@/lib/hooks";
import { qk } from "@/lib/queries/keys";

/**
 * After an admin sets a one-time password, the user must choose their own before using the console.
 * The dialog cannot be dismissed; signing out is the only other way out.
 */
export function PasswordGate() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const next = String(f.get("new_password"));
    if (next !== String(f.get("confirm_password"))) {
      setError("The two new passwords do not match.");
      return;
    }
    setSaving(true);
    setError(null);
    const res = await fetch("/api/auth/change-password", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ current_password: String(f.get("current_password")), new_password: next }),
    });
    setSaving(false);
    if (!res.ok) {
      setError(errorMessage(await res.json().catch(() => null)));
      return;
    }
    toast.success("Password changed. Other devices were signed out.");
    await qc.invalidateQueries({ queryKey: qk.me });
  }

  const open = !!me?.must_change_password;
  return (
    <Dialog open={open} disablePointerDismissal onOpenChange={() => undefined}>
      <DialogContent showCloseButton={false} className="sm:max-w-md">
        <DialogHeader>
          <span className="mb-1 grid size-10 place-items-center rounded-full bg-primary/10 text-primary">
            <KeyRound className="size-5" />
          </span>
          <DialogTitle className="font-heading text-lg">Choose your own password</DialogTitle>
          <DialogDescription>
            You signed in with a one-time password from an administrator. Set a new one to continue.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={onSubmit} className="space-y-3">
          <div className="space-y-1">
            <Label htmlFor="current_password">One-time password</Label>
            <Input id="current_password" name="current_password" type="password" autoComplete="current-password" required />
          </div>
          <div className="space-y-1">
            <Label htmlFor="new_password">New password</Label>
            <Input id="new_password" name="new_password" type="password" autoComplete="new-password" minLength={8} required />
            <p className="text-xs text-muted-foreground">At least 8 characters.</p>
          </div>
          <div className="space-y-1">
            <Label htmlFor="confirm_password">Repeat new password</Label>
            <Input id="confirm_password" name="confirm_password" type="password" autoComplete="new-password" minLength={8} required />
          </div>
          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <div className="flex items-center justify-between gap-3 pt-2">
            <Button type="button" variant="ghost" onClick={logout}>
              Sign out
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : "Set password"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

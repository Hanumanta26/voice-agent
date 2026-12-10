"use client";

import { Button } from "@/components/ui/button";
import { logout } from "@/lib/hooks";

/**
 * Shown when loading the signed-in user fails for a reason other than an ended session.
 * useMe already sends a 401 to the sign-in page, so an error that reaches here means the API or this web server
 * could not answer: say so, and offer a retry rather than a sign-in that would fail the same way.
 */
export function MeLoadError({ onRetry, retrying }: { onRetry: () => void; retrying: boolean }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-4 text-center text-muted-foreground">
      <p className="font-medium text-foreground">We can&apos;t reach the server right now.</p>
      <p className="max-w-sm text-sm">You are still signed in. Check your connection, then try again in a moment.</p>
      <div className="flex gap-2">
        <Button onClick={onRetry} disabled={retrying}>
          {retrying ? "Trying again…" : "Try again"}
        </Button>
        <Button variant="outline" onClick={logout}>
          Sign out
        </Button>
      </div>
    </main>
  );
}

import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";

// The shell reads the URL (org id, active page), so it streams in behind Suspense.
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading…</div>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}

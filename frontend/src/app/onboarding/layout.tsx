import { Suspense } from "react";

// The setup form reads the URL (org id), so it streams in behind Suspense.
export default function Layout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading…</div>}>{children}</Suspense>;
}

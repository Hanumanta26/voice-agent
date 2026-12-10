"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { MeLoadError } from "@/components/shell/me-load-error";
import { Button } from "@/components/ui/button";
import { logout, useMe } from "@/lib/hooks";

// Landing after login: go to the user's first org, or the admin area for platform admins.
export default function Home() {
  const router = useRouter();
  const { data: me, error, refetch, isFetching } = useMe();

  useEffect(() => {
    if (!me) return;
    // Platform admins land on the platform console; everyone else in their first organization.
    const first = me.memberships[0];
    if (me.is_platform_admin) router.replace("/admin");
    else if (first?.org.needs_onboarding && first.role === "OWNER") router.replace(`/onboarding/${first.org.id}`);
    else if (first) router.replace(`/orgs/${first.org.id}${first.org.plan === "TRIAL" ? "/playground" : ""}`);
  }, [me, router]);

  // A real 401 never gets here: useMe sends it to the sign-in page.
  if (error && !me) return <MeLoadError onRetry={() => refetch()} retrying={isFetching} />;
  if (me && me.memberships.length === 0 && !me.is_platform_admin) {
    return (
      <Centered>
        <p>Your account is not part of any organization yet. Ask your admin to add you.</p>
        <Button variant="outline" onClick={logout}>
          Sign out
        </Button>
      </Centered>
    );
  }
  return <Opening slowHint={!!me} />;
}

// How long before "Opening…" offers a reload. The first visit to a page in local development compiles it first,
// which can take a while; in production this only shows if something is wrong.
const SLOW_AFTER_MS = 15_000;

function Opening({ slowHint }: { slowHint: boolean }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <Centered>
      <Loader2 className="size-5 animate-spin" aria-hidden />
      <p role="status">{slowHint ? "Opening your workspace…" : "Loading…"}</p>
      {slow && (
        <>
          <p className="max-w-sm text-sm">This is taking longer than usual.</p>
          <Button variant="outline" onClick={() => window.location.reload()}>
            Reload page
          </Button>
        </>
      )}
    </Centered>
  );
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-4 text-center text-muted-foreground">
      {children}
    </main>
  );
}

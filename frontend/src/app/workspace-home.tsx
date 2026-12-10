"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { logout, useMe } from "@/lib/hooks";

// Landing after login: go to the user's first org, or the admin area for platform admins.
export default function Home() {
  const router = useRouter();
  const { data: me, error } = useMe();

  useEffect(() => {
    if (!me) return;
    // Platform admins land on the platform console; everyone else in their first organization.
    const first = me.memberships[0];
    if (me.is_platform_admin) router.replace("/admin");
    else if (first?.org.needs_onboarding && first.role === "OWNER") router.replace(`/onboarding/${first.org.id}`);
    else if (first) router.replace(`/orgs/${first.org.id}${first.org.plan === "TRIAL" ? "/playground" : ""}`);
  }, [me, router]);

  if (error) {
    return (
      <Centered>
        <p>Your session has expired.</p>
        <Button onClick={logout}>Sign in again</Button>
      </Centered>
    );
  }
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
  return <Centered>Loading…</Centered>;
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-4 text-center text-muted-foreground">
      {children}
    </main>
  );
}

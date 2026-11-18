"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { useMyRole, useOrgId } from "@/lib/hooks";

const NEXT_STEPS = [
  { href: "/team", title: "Invite your team", text: "Add people and give each a role." },
  { href: "/developers", title: "Create an API key", text: "Let your systems start calls and read results." },
  { href: "/agents", title: "Build your first agent", text: "Coming in Phase 1: prompt-mode agents and test calls." },
];

export default function OrgDashboard() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const { data: org } = useQuery({
    queryKey: ["org", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}", { params: { path: { org_id: orgId } } })),
  });

  return (
    <>
      <PageHeader
        title={org?.name ?? "Dashboard"}
        description="Calls, minutes and campaign results will show here from Phase 1."
        action={role && <Badge variant="secondary">Your role: {role}</Badge>}
      />
      <div className="grid gap-4 md:grid-cols-3">
        {NEXT_STEPS.map((s) => (
          <Link key={s.href} href={`/orgs/${orgId}${s.href}`}>
            <Card className="h-full transition-colors hover:bg-muted/50">
              <CardHeader>
                <CardTitle className="text-base">{s.title}</CardTitle>
                <CardDescription>{s.text}</CardDescription>
              </CardHeader>
            </Card>
          </Link>
        ))}
      </div>
      {org && (
        <Card className="mt-6">
          <CardHeader>
            <CardTitle className="text-base">Organization</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm sm:grid-cols-3">
            <div>
              <span className="text-muted-foreground">Slug</span>
              <div className="font-mono">{org.slug}</div>
            </div>
            <div>
              <span className="text-muted-foreground">Status</span>
              <div>{org.status}</div>
            </div>
            <div>
              <span className="text-muted-foreground">Concurrent calls allowed</span>
              <div>{org.concurrency_limit}</div>
            </div>
          </CardContent>
        </Card>
      )}
    </>
  );
}

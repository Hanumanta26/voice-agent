"use client";

import {
  AudioLines,
  BarChart3,
  Bot,
  Building2,
  KeyRound,
  LayoutDashboard,
  Library,
  LogOut,
  Megaphone,
  PhoneCall,
  Phone,
  Settings,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { logout, useMe, useOrgId } from "@/lib/hooks";

const ORG_NAV = [
  { href: "", label: "Dashboard", icon: LayoutDashboard },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/calls", label: "Calls", icon: PhoneCall },
  { href: "/campaigns", label: "Campaigns", icon: Megaphone },
  { href: "/numbers", label: "Phone numbers", icon: Phone },
  { href: "/usage", label: "Usage", icon: BarChart3 },
  { href: "/knowledge", label: "Knowledge", icon: Library },
  { href: "/developers", label: "Developers", icon: KeyRound },
  { href: "/team", label: "Team", icon: Users },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const orgId = useOrgId();
  const { data: me } = useMe();

  const orgs = me?.memberships.map((m) => m.org) ?? [];
  const base = orgId ? `/orgs/${orgId}` : "";

  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-60 shrink-0 flex-col border-r bg-muted/30 md:flex">
        <div className="flex h-14 items-center gap-2 border-b px-4 font-semibold">
          <AudioLines className="size-5" /> Voice Agents
        </div>
        <nav className="flex-1 space-y-1 p-2">
          {orgId &&
            ORG_NAV.map(({ href, label, icon: Icon }) => {
              const target = `${base}${href}`;
              const active = href === "" ? pathname === base : pathname.startsWith(target);
              return (
                <Link
                  key={label}
                  href={target}
                  className={cn(
                    "flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-muted",
                    active && "bg-muted font-medium",
                  )}
                >
                  <Icon className="size-4" /> {label}
                </Link>
              );
            })}
          {me?.is_platform_admin && (
            <>
              <div className="px-3 pt-4 pb-1 text-xs font-medium uppercase text-muted-foreground">Platform</div>
              <Link
                href="/admin/orgs"
                className={cn(
                  "flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-muted",
                  pathname.startsWith("/admin/orgs") && "bg-muted font-medium",
                )}
              >
                <Building2 className="size-4" /> Organizations
              </Link>
              <Link
                href="/admin/numbers"
                className={cn(
                  "flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-muted",
                  pathname.startsWith("/admin/numbers") && "bg-muted font-medium",
                )}
              >
                <Phone className="size-4" /> Phone numbers
              </Link>
            </>
          )}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center gap-3 border-b px-4">
          {orgs.length > 0 && (
            <select
              aria-label="Organization"
              className="h-9 rounded-md border bg-background px-2 text-sm"
              value={orgId ?? ""}
              onChange={(e) => router.push(`/orgs/${e.target.value}`)}
            >
              {!orgId && <option value="">Choose an organization</option>}
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          )}
          <div className="ml-auto flex items-center gap-3 text-sm text-muted-foreground">
            <span className="hidden sm:inline">{me?.email}</span>
            <Button variant="ghost" size="sm" onClick={logout}>
              <LogOut className="size-4" /> Sign out
            </Button>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-8">{children}</main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function ComingSoon({ title, phase, items }: { title: string; phase: string; items: string[] }) {
  return (
    <>
      <PageHeader title={title} description={`Arrives in ${phase}.`} />
      <div className="rounded-lg border border-dashed p-6">
        <p className="mb-3 text-sm font-medium">Planned for this page</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>
    </>
  );
}

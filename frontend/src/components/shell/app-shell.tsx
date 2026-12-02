"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Check,
  ChevronsUpDown,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Search,
  Sun,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useState, type ReactNode } from "react";

import { LIVE_STATUSES } from "@/components/calls/call-status";
import { CommandMenu, useCommandMenu } from "@/components/shell/command-menu";
import { ADMIN_NAV, ORG_NAV, type NavItem } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { api, unwrap } from "@/lib/api/client";
import { logout, useMe, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";

/** Calls that are queued, ringing or in progress right now, refreshed every 15 seconds. */
function useLiveCallCount(orgId: string | undefined): number {
  const { data } = useQuery({
    queryKey: ["calls", orgId, "live-count"],
    enabled: !!orgId,
    refetchInterval: 15_000,
    queryFn: async () =>
      unwrap(await api.GET("/v1/orgs/{org_id}/calls", { params: { path: { org_id: orgId! }, query: { limit: 50 } } })),
  });
  return data?.filter((c) => LIVE_STATUSES.has(c.status)).length ?? 0;
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5 font-heading text-[15px] font-extrabold tracking-tight">
      <span className="grid size-7 place-items-center rounded-lg bg-primary text-primary-foreground">
        <svg viewBox="0 0 24 24" className="size-4" aria-hidden="true">
          <path
            d="M5 12v0M8.5 9v6M12 6v12M15.5 9v6M19 11v2"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
          />
        </svg>
      </span>
      Voice Agents
    </div>
  );
}

function NavLink({
  item,
  href,
  active,
  badge,
  onNavigate,
}: {
  item: NavItem;
  href: string;
  active: boolean;
  badge?: number;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  return (
    <Link
      href={href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative flex min-h-9 items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-sidebar-foreground/80 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        active &&
          "bg-background font-medium text-sidebar-foreground shadow-xs ring-1 ring-sidebar-border before:absolute before:top-2 before:bottom-2 before:-left-0.5 before:w-[3px] before:rounded-full before:bg-primary",
      )}
    >
      <Icon className={cn("size-4", active ? "text-primary" : "text-muted-foreground")} />
      {item.label}
      {!!badge && (
        <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-live/12 px-2 py-0.5 text-[11px] font-semibold text-live">
          <span className="size-1.5 rounded-full bg-current motion-safe:animate-pulse" />
          {badge} live
        </span>
      )}
    </Link>
  );
}

function SidebarNav({ isAdmin, onNavigate }: { isAdmin: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const orgId = useOrgId();
  const live = useLiveCallCount(orgId);
  const base = orgId ? `/orgs/${orgId}` : "";
  return (
    <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-4">
      {orgId &&
        ORG_NAV.map(({ group, items }) => (
          <div key={group ?? "top"} className="pb-1">
            {group && <div className="px-3 pt-4 pb-1.5 text-xs font-medium text-muted-foreground">{group}</div>}
            {items.map((item) => {
              const href = `${base}${item.href}`;
              const active = item.href === "" ? pathname === base : pathname.startsWith(href);
              return (
                <NavLink
                  key={item.label}
                  item={item}
                  href={href}
                  active={active}
                  badge={item.live ? live : 0}
                  onNavigate={onNavigate}
                />
              );
            })}
          </div>
        ))}
      {isAdmin && (
        <div className="pb-1">
          <div className="px-3 pt-4 pb-1.5 text-xs font-medium text-muted-foreground">Platform</div>
          {ADMIN_NAV.map((item) => (
            <NavLink
              key={item.href}
              item={item}
              href={item.href}
              active={pathname.startsWith(item.href)}
              onNavigate={onNavigate}
            />
          ))}
        </div>
      )}
    </nav>
  );
}

function OrgSwitcher({ onNavigate }: { onNavigate?: () => void }) {
  const router = useRouter();
  const orgId = useOrgId();
  const { data: me } = useMe();
  const orgs = me?.memberships.map((m) => m.org) ?? [];
  if (orgs.length === 0) return null;
  const current = orgs.find((o) => o.id === orgId);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex min-h-11 w-full items-center gap-2.5 rounded-lg border bg-background px-2.5 py-2 text-left text-sm shadow-xs outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
        <span className="grid size-7 shrink-0 place-items-center rounded-md bg-muted font-heading text-xs font-bold">
          {(current?.name ?? "?").slice(0, 2).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">{current?.name ?? "Choose an organization"}</span>
          {current && <span className="block truncate text-xs text-muted-foreground">{current.slug}</span>}
        </span>
        <ChevronsUpDown className="size-4 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Organizations</DropdownMenuLabel>
          {orgs.map((o) => (
            <DropdownMenuItem key={o.id} onClick={() => {
                router.push(`/orgs/${o.id}`);
                onNavigate?.();
              }}>
              <span className="truncate">{o.name}</span>
              {o.id === orgId && <Check className="ml-auto" />}
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function UserMenu() {
  const { data: me } = useMe();
  const { theme, setTheme } = useTheme();
  const email = me?.email ?? "";
  const initials = (me?.full_name || email).split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("");
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label="Account menu"
        className="grid size-9 place-items-center rounded-full bg-primary/12 font-heading text-xs font-bold text-primary outline-none hover:bg-primary/20 focus-visible:ring-2 focus-visible:ring-ring"
      >
        {initials || "?"}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            <span className="block truncate text-sm font-medium text-foreground">{me?.full_name || "Signed in"}</span>
            <span className="block truncate text-xs font-normal">{email}</span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Theme</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={theme ?? "system"} onValueChange={(v) => setTheme(String(v))}>
            <DropdownMenuRadioItem value="light">
              <Sun /> Light
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="dark">
              <Moon /> Dark
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="system">
              <Monitor /> Match system
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={logout}>
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function SidebarBody({ isAdmin, onNavigate }: { isAdmin: boolean; onNavigate?: () => void }) {
  return (
    <>
      <div className="flex h-16 items-center px-5">
        <Logo />
      </div>
      <div className="px-3 pb-2">
        <OrgSwitcher onNavigate={onNavigate} />
      </div>
      <SidebarNav isAdmin={isAdmin} onNavigate={onNavigate} />
    </>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  const isAdmin = !!me?.is_platform_admin;
  const [menuOpen, setMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useCommandMenu();

  return (
    <div className="flex min-h-screen">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <CommandMenu open={commandOpen} onOpenChange={setCommandOpen} />
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-sidebar-border bg-sidebar md:flex">
        <SidebarBody isAdmin={isAdmin} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur md:px-8">
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger render={<Button variant="ghost" size="icon-lg" className="md:hidden" aria-label="Open menu" />}>
              <Menu />
            </SheetTrigger>
            <SheetContent>
              <SheetTitle>Menu</SheetTitle>
              <SidebarBody isAdmin={isAdmin} onNavigate={() => setMenuOpen(false)} />
            </SheetContent>
          </Sheet>
          <div className="md:hidden">
            <Logo />
          </div>
          <div className="ml-auto flex items-center gap-3">
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              aria-label="Search and commands"
              aria-keyshortcuts="Control+K Meta+K"
              className="flex h-9 items-center gap-2 rounded-lg border bg-muted/40 px-3 text-sm text-muted-foreground transition-colors outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring sm:w-64"
            >
              <Search className="size-4" />
              <span className="hidden flex-1 text-left sm:inline">Search or jump to…</span>
              <kbd className="hidden rounded border bg-background px-1.5 font-mono text-[10px] sm:inline">Ctrl K</kbd>
            </button>
            <UserMenu />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl flex-1 p-4 outline-none md:p-8">{children}</main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-heading text-3xl font-extrabold tracking-tight text-balance">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

/** What a list shows when it has nothing yet: what goes here, and the one action that fills it. */
export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center rounded-xl border border-dashed px-6 py-12 text-center">
      {Icon && (
        <span className="mb-4 grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
          <Icon className="size-5" />
        </span>
      )}
      <h3 className="font-heading text-base font-bold">{title}</h3>
      {description && <p className="mt-1 max-w-sm text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ComingSoon({ title, phase, items }: { title: string; phase: string; items: string[] }) {
  return (
    <>
      <PageHeader title={title} description={`Arrives in ${phase}.`} />
      <div className="rounded-xl border border-dashed p-6">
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

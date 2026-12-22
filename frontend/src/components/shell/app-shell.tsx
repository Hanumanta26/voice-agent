"use client";

import {
  Check,
  ChevronRight,
  ChevronsUpDown,
  PanelLeft,
  CircleAlert,
  LockKeyhole,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Search,
  ShieldCheck,
  Sun,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useEffect, useState, type ReactNode } from "react";

import { Brand } from "./brand";
import { CommandMenu, useCommandMenu } from "@/components/shell/command-menu";
import { PasswordGate } from "@/components/shell/password-gate";
import { ADMIN_NAV, ADMIN_NAV_GROUPS, ORG_NAV, WORKSPACE_NAV, isAdminActive, isTrialLocked, isWorkspaceActive, type NavItem } from "@/components/shell/nav";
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
import { useAdminLiveCalls } from "@/lib/queries/admin";
import { useLiveCallCount } from "@/lib/queries/calls";
import { useOrg } from "@/lib/queries/org";
import { logout, useMe, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { REFRESH } from "@/lib/refresh";

/** Calls running on the whole platform, for the admin sidebar badge. Shares its cache with the Live calls page. */
function useAdminLiveCount(enabled: boolean): number {
  return useAdminLiveCalls({ enabled, poll: REFRESH.ACTIVE }).data?.calls.length ?? 0;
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
        "relative flex min-h-9 items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium text-sidebar-foreground/80 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        active &&
          "bg-accent font-semibold text-accent-foreground hover:bg-accent hover:text-accent-foreground",
      )}
    >
      <Icon className={cn("size-[17px] shrink-0", !active && "text-muted-foreground")} />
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
  const { data: workspace } = useOrg(orgId ?? "", { enabled: !!orgId });
  const { data: me } = useMe();
  const plan = workspace?.plan ?? me?.memberships.find(({ org }) => org.id === orgId)?.org.plan;
  const live = useLiveCallCount(orgId);
  const adminLive = useAdminLiveCount(isAdmin);
  const base = orgId ? `/orgs/${orgId}` : "";
  const inAdmin = pathname.startsWith("/admin");
  return (
    <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-4">
      {orgId &&
        ORG_NAV.map(({ group, items }) => (
          <div key={group ?? "top"} className="pb-1">
            {group && <div className="eyebrow px-3 pt-2.5 pb-1 text-muted-foreground">{group}</div>}
            {items.map((item) => {
              if (isTrialLocked(item.href, plan)) {
                const Icon = item.icon;
                return (
                  <div key={item.href} className="flex min-h-9 items-center gap-3 px-3 py-2 text-[13px] text-muted-foreground" title="Available in customer workspaces">
                    <Icon className="size-4 shrink-0" aria-hidden="true" />
                    {item.label}
                    <LockKeyhole className="ml-auto size-3.5 shrink-0" aria-hidden="true" />
                    <span className="sr-only">Available in customer workspaces</span>
                  </div>
                );
              }
              const href = `${base}${item.href}`;
              const active = isWorkspaceActive(pathname, base, item.href);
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
      {isAdmin && orgId && !inAdmin && (
        <div className="pb-1">
          <div className="eyebrow px-3 pt-2.5 pb-1 text-muted-foreground">Platform</div>
          <NavLink item={ADMIN_NAV_GROUPS[0].items[0]} href="/admin" active={false} onNavigate={onNavigate} />
        </div>
      )}
      {isAdmin &&
        (inAdmin || !orgId) &&
        ADMIN_NAV_GROUPS.map(({ group, items }) => (
          <div key={group} className="pb-1">
            <div className="eyebrow px-3 pt-2.5 pb-1 text-muted-foreground">{group}</div>
            {items.map((item) => (
              <NavLink
                key={item.href}
                item={item}
                href={item.href}
                active={isAdminActive(pathname, item.href)}
                badge={item.live ? adminLive : 0}
                onNavigate={onNavigate}
              />
            ))}
          </div>
        ))}
    </nav>
  );
}

function OrgSwitcher({ onNavigate }: { onNavigate?: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const orgId = useOrgId();
  const { data: me } = useMe();
  const orgs = me?.memberships.map((m) => m.org) ?? [];
  const inAdmin = pathname.startsWith("/admin");
  // A platform admin may open an organization they are not a member of: name it from the org record once a page
  // (the dashboard, settings) has loaded it. Read-only on purpose: fetching it here would race the page's own
  // hydration and make the server and browser render different headings.
  const { data: visited } = useOrg(orgId ?? "", { enabled: false });
  if (orgs.length === 0 && !me?.is_platform_admin) return null;
  const current = inAdmin ? undefined : (orgs.find((o) => o.id === orgId) ?? visited);
  const title = inAdmin ? "Platform console" : (current?.name ?? "Choose an organization");
  const subtitle = inAdmin ? "All organizations" : current?.slug;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex min-h-11 w-full items-center gap-2.5 rounded-lg border bg-card px-2.5 py-1.5 text-left text-sm shadow-xs outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
        <span
          className={cn(
            "grid size-7 shrink-0 place-items-center rounded-md font-heading text-xs font-bold",
            inAdmin ? "bg-primary text-primary-foreground" : "bg-secondary text-secondary-foreground",
          )}
        >
          {inAdmin ? <ShieldCheck className="size-4" /> : (current?.name ?? "—").slice(0, 2).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">{title}</span>
          {subtitle && <span className="block truncate text-xs text-muted-foreground">{subtitle}</span>}
        </span>
        <ChevronsUpDown className="size-4 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64">
        {me?.is_platform_admin && (
          <>
            <DropdownMenuGroup>
              <DropdownMenuItem
                onClick={() => {
                  router.push("/admin");
                  onNavigate?.();
                }}
              >
                <ShieldCheck /> Platform console
                {inAdmin && <Check className="ml-auto" />}
              </DropdownMenuItem>
            </DropdownMenuGroup>
            {orgs.length > 0 && <DropdownMenuSeparator />}
          </>
        )}
        <DropdownMenuGroup>
          {orgs.length > 0 && <DropdownMenuLabel>Your organizations</DropdownMenuLabel>}
          {orgs.map((o) => (
            <DropdownMenuItem key={o.id} onClick={() => {
                router.push(`/orgs/${o.id}`);
                onNavigate?.();
              }}>
              <span className="truncate">{o.name}</span>
              {o.id === orgId && !inAdmin && <Check className="ml-auto" />}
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
        {initials || "—"}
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
      <div className="flex h-14 shrink-0 items-center px-5">
        <Brand />
      </div>
      <div className="px-3 pt-1 pb-3">
        <OrgSwitcher onNavigate={onNavigate} />
      </div>
      <SidebarNav isAdmin={isAdmin} onNavigate={onNavigate} />
    </>
  );
}

function HeaderLocation() {
  const pathname = usePathname();
  const orgId = useOrgId();
  const { data: workspace } = useOrg(orgId ?? "", { enabled: !!orgId });
  const { data: me } = useMe();
  const inAdmin = pathname.startsWith("/admin");
  const base = orgId ? `/orgs/${orgId}` : "";
  const section = inAdmin
    ? ADMIN_NAV.find((item) => isAdminActive(pathname, item.href))
    : WORKSPACE_NAV.find((item) => isWorkspaceActive(pathname, base, item.href));
  const name = inAdmin ? "Platform console" : (workspace?.name ?? me?.memberships.find(({ org }) => org.id === orgId)?.org.name ?? "Workspace");
  return (
    <div className="flex min-w-0 flex-col justify-center md:flex-row md:items-center md:gap-2">
      <Link href={inAdmin ? "/admin" : base || "/"} className="truncate text-xs font-medium text-muted-foreground hover:text-foreground md:text-sm">
        {name}
      </Link>
      {section && <>
        <ChevronRight className="hidden size-3.5 shrink-0 text-muted-foreground md:block" aria-hidden="true" />
        <span className="truncate text-sm font-semibold">{section.label}</span>
      </>}
    </div>
  );
}

/** A workspace made by self-serve sign-up shows the setup form first, until its owner has filled it in. */
function useOnboardingRedirect() {
  const router = useRouter();
  const orgId = useOrgId();
  const { data: me } = useMe();
  const membership = me?.memberships.find((m) => m.org.id === orgId);
  const pending = !!membership?.org.needs_onboarding && membership.role === "OWNER" && !me?.is_platform_admin;
  useEffect(() => {
    if (pending) router.replace(`/onboarding/${orgId}`);
  }, [pending, orgId, router]);
}

export function AppShell({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  const isAdmin = !!me?.is_platform_admin;
  const [collapsed, setCollapsed] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useCommandMenu();
  useOnboardingRedirect();

  return (
    <div className="flex min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <CommandMenu open={commandOpen} onOpenChange={setCommandOpen} />
      <PasswordGate />
      <aside id="workspace-navigation" className={cn("sticky top-0 hidden h-dvh w-52 shrink-0 flex-col border-r border-sidebar-border bg-sidebar xl:w-56", !collapsed && "md:flex")}>
        <SidebarBody isAdmin={isAdmin} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-card/95 px-3 backdrop-blur md:gap-4 md:px-7">
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger render={<Button variant="ghost" size="icon-lg" className="md:hidden" aria-label="Open menu" />}>
              <Menu />
            </SheetTrigger>
            <SheetContent>
              <SheetTitle>Menu</SheetTitle>
              <SidebarBody isAdmin={isAdmin} onNavigate={() => setMenuOpen(false)} />
            </SheetContent>
          </Sheet>
          <Button variant="ghost" size="icon" aria-label={collapsed ? "Show navigation" : "Hide navigation"}
            className="hidden text-muted-foreground md:inline-flex" aria-expanded={!collapsed}
            aria-controls="workspace-navigation" onClick={() => setCollapsed(v => !v)}>
            <PanelLeft />
          </Button>
          <HeaderLocation />
          <div className="ml-auto flex shrink-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              aria-label="Search and commands"
              aria-keyshortcuts="Control+K Meta+K"
              className="flex min-h-11 items-center gap-2 rounded-lg border bg-background px-3 text-sm text-muted-foreground transition-colors outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring md:min-h-9 lg:w-64"
            >
              <Search className="size-4" />
              <span className="hidden flex-1 text-left lg:inline">Search or jump to…</span>
              <kbd className="hidden rounded border bg-background px-1.5 font-mono text-[10px] lg:inline">Ctrl K</kbd>
            </button>
            <UserMenu />
          </div>
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full min-w-0 max-w-[98rem] flex-1 p-4 outline-none sm:p-6 xl:px-8">{children}</main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-center justify-between gap-x-5 gap-y-3">
      <div className="min-w-0">
        <h1 className="font-heading text-[26px] leading-tight font-semibold tracking-[-0.025em] wrap-anywhere sm:text-[29px]">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function LoadError({ title, retry }: { title: string; retry: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-card p-4">
      <CircleAlert className="size-5 shrink-0 text-destructive" aria-hidden="true" />
      <p role="alert" className="min-w-0 flex-1 text-sm font-medium">{title}</p>
      <Button variant="outline" onClick={retry}>Try again</Button>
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
    <div className="surface flex flex-col items-center px-5 py-14 text-center sm:py-20">
      {Icon && (
        <span className="mb-6 grid size-14 place-items-center rounded-2xl bg-accent text-primary ring-8 ring-accent/40">
          <Icon className="size-5" />
        </span>
      )}
      <h3 className="font-heading text-lg font-semibold">{title}</h3>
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

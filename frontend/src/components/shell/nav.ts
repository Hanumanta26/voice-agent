import {
  Activity,
  BarChart3,
  Bot,
  Building2,
  Gauge,
  HeartPulse,
  History,
  List,
  ReceiptText,
  ShieldCheck,
  UserCog,
  KeyRound,
  LayoutDashboard,
  Library,
  Megaphone,
  Phone,
  PhoneCall,
  Settings,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

/** Sidebar and command menu entries. Org hrefs are relative to /orgs/<id>. */
export type NavItem = { href: string; label: string; icon: LucideIcon; live?: boolean };

export const ORG_NAV: { group: string | null; items: NavItem[] }[] = [
  { group: null, items: [{ href: "", label: "Dashboard", icon: LayoutDashboard }] },
  {
    group: "Build",
    items: [
      { href: "/agents", label: "Agents", icon: Bot },
      { href: "/playground", label: "Playground", icon: PhoneCall },
      { href: "/knowledge", label: "Knowledge", icon: Library },
    ],
  },
  {
    group: "Run",
    items: [
      { href: "/calls", label: "Calls", icon: PhoneCall, live: true },
      { href: "/campaigns", label: "Campaigns", icon: Megaphone },
      { href: "/numbers", label: "Phone numbers", icon: Phone },
    ],
  },
  {
    group: "Measure",
    items: [
      { href: "/usage", label: "Usage", icon: BarChart3 },
      { href: "/billing", label: "Billing", icon: Wallet },
    ],
  },
  {
    group: "Organization",
    items: [
      { href: "/team", label: "Team", icon: Users },
      { href: "/developers", label: "Developers", icon: KeyRound },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

/** The platform admin console, grouped by what the admin is doing. */
export const ADMIN_NAV_GROUPS: { group: string; items: NavItem[] }[] = [
  {
    group: "Monitor",
    items: [
      { href: "/admin", label: "Command center", icon: Gauge },
      { href: "/admin/live", label: "Live calls", icon: Activity, live: true },
      { href: "/admin/calls", label: "Call log", icon: List },
      { href: "/admin/quality", label: "Call quality", icon: BarChart3 },
      { href: "/admin/health", label: "System health", icon: HeartPulse },
    ],
  },
  {
    group: "Customers",
    items: [
      { href: "/admin/trials", label: "Trials and credit", icon: Users },
      { href: "/admin/orgs", label: "Organizations", icon: Building2 },
      { href: "/admin/users", label: "Users", icon: UserCog },
      { href: "/admin/campaigns", label: "Campaigns", icon: Megaphone },
      { href: "/admin/numbers", label: "Phone numbers", icon: Phone },
    ],
  },
  { group: "Billing", items: [{ href: "/admin/billing", label: "Billing", icon: ReceiptText }] },
  {
    group: "Govern",
    items: [
      { href: "/admin/audit", label: "Audit log", icon: History },
      { href: "/admin/security", label: "Sign-ins", icon: ShieldCheck },
    ],
  },
];

export const ADMIN_NAV: NavItem[] = ADMIN_NAV_GROUPS.flatMap((g) => g.items);
export const WORKSPACE_NAV = ORG_NAV.flatMap((g) => g.items);

const CUSTOMER_PAGES = new Set(["/knowledge", "/campaigns", "/numbers", "/team", "/developers"]);

export function isTrialLocked(href: string, plan: string | undefined): boolean {
  return plan === "TRIAL" && CUSTOMER_PAGES.has(href);
}

export function isWorkspaceActive(pathname: string, base: string, href: string): boolean {
  const target = base + href;
  return pathname === target || (href !== "" && pathname.startsWith(`${target}/`));
}

/** Is `href` the active admin page? "/admin" matches only itself; the rest match their subpages too. */
export function isAdminActive(pathname: string, href: string): boolean {
  return href === "/admin" ? pathname === "/admin" : pathname === href || pathname.startsWith(`${href}/`);
}

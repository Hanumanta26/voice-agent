import {
  BarChart3,
  Bot,
  Building2,
  KeyRound,
  LayoutDashboard,
  Library,
  Megaphone,
  Phone,
  PhoneCall,
  Settings,
  Users,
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
  { group: "Measure", items: [{ href: "/usage", label: "Usage", icon: BarChart3 }] },
  {
    group: "Organization",
    items: [
      { href: "/team", label: "Team", icon: Users },
      { href: "/developers", label: "Developers", icon: KeyRound },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

export const ADMIN_NAV: NavItem[] = [
  { href: "/admin/orgs", label: "Organizations", icon: Building2 },
  { href: "/admin/numbers", label: "Phone numbers", icon: Phone },
];

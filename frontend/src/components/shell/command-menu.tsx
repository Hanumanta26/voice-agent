"use client";

import { Bot, Building2, CornerDownLeft, LogOut, Monitor, Moon, Plus, Search, Sun, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { ADMIN_NAV, ORG_NAV, isTrialLocked } from "@/components/shell/nav";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { canBuildAgents, logout, useMe, useMyRole, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useAgents } from "@/lib/queries/agents";
import { useOrg } from "@/lib/queries/org";

type Command = { id: string; group: string; label: string; hint?: string; keywords?: string; icon: LucideIcon; run: () => void };

/** Open state for the command menu, toggled with Ctrl+K / Cmd+K anywhere in the app. */
export function useCommandMenu() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return [open, setOpen] as const;
}

export function CommandMenu({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="top-[12%] translate-y-0 gap-0 overflow-hidden p-0 data-open:slide-in-from-top-2 sm:max-w-xl"
      >
        <DialogTitle className="sr-only">Go to or do something</DialogTitle>
        {/* Mounted only while open, so each opening starts with an empty search. */}
        {open && <CommandList close={() => onOpenChange(false)} />}
      </DialogContent>
    </Dialog>
  );
}

function CommandList({ close }: { close: () => void }) {
  const router = useRouter();
  const orgId = useOrgId();
  const role = useMyRole(orgId);
  const { data: me } = useMe();
  const { setTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listRef = useRef<HTMLUListElement>(null);
  const listId = useId();

  const { data: agents } = useAgents(orgId);
  const { data: workspace } = useOrg(orgId ?? "", { enabled: !!orgId });
  const plan = workspace?.plan ?? me?.memberships.find(({ org }) => org.id === orgId)?.org.plan;

  const commands = useMemo<Command[]>(() => {
    const go = (href: string) => () => {
      router.push(href);
      close();
    };
    const base = orgId ? `/orgs/${orgId}` : "";
    const list: Command[] = [];
    if (orgId) {
      for (const { group, items } of ORG_NAV) {
        for (const item of items) {
          if (isTrialLocked(item.href, plan)) continue;
          list.push({ id: `nav${item.href}`, group: "Pages", label: item.label, hint: group ?? undefined, icon: item.icon, run: go(`${base}${item.href}`) });
        }
      }
    }
    if (me?.is_platform_admin) {
      for (const item of ADMIN_NAV) {
        list.push({ id: `admin${item.href}`, group: "Pages", label: item.label, hint: "Platform", icon: item.icon, run: go(item.href) });
      }
    }
    if (orgId && canBuildAgents(role)) {
      list.push({ id: "new-agent", group: "Actions", label: "New agent", keywords: "create build", icon: Plus, run: go(`${base}/agents/new`) });
    }
    for (const a of agents ?? []) {
      list.push({ id: `agent-${a.id}`, group: "Agents", label: a.name, hint: "Open and test", keywords: "agent test call", icon: Bot, run: go(`${base}/agents/${a.id}`) });
    }
    for (const m of me?.memberships ?? []) {
      if (m.org.id === orgId) continue;
      list.push({
        id: `org-${m.org.id}`,
        group: "Organizations",
        label: `Switch to ${m.org.name}`,
        keywords: m.org.slug,
        icon: Building2,
        run: go(`/orgs/${m.org.id}`),
      });
    }
    const theme = (value: string, label: string, icon: LucideIcon): Command => ({
      id: `theme-${value}`,
      group: "Actions",
      label,
      keywords: "theme appearance mode colour color",
      icon,
      run: () => {
        setTheme(value);
        close();
      },
    });
    list.push(theme("light", "Light theme", Sun), theme("dark", "Dark theme", Moon), theme("system", "Match system theme", Monitor));
    list.push({ id: "logout", group: "Actions", label: "Sign out", keywords: "log out logout", icon: LogOut, run: logout });
    return list;
  }, [orgId, role, me, agents, plan, router, setTheme, close]);

  const needle = query.trim().toLowerCase();
  const shown = needle
    ? commands.filter((c) => `${c.label} ${c.hint ?? ""} ${c.keywords ?? ""} ${c.group}`.toLowerCase().includes(needle))
    : commands;
  const current = Math.min(active, Math.max(0, shown.length - 1));

  function move(to: number) {
    const next = (to + shown.length) % Math.max(1, shown.length);
    setActive(next);
    listRef.current?.querySelector(`[data-index="${next}"]`)?.scrollIntoView({ block: "nearest" });
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      move(current + 1);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      move(current - 1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      shown[current]?.run();
    }
  }

  let lastGroup = "";
  return (
    <>
      <div className="flex items-center gap-3 border-b px-4">
        <Search className="size-4 shrink-0 text-muted-foreground" />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={shown[current] ? `${listId}-${current}` : undefined}
          aria-label="Search pages, agents and actions"
          placeholder="Search pages, agents and actions…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          className="h-12 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-muted-foreground sm:text-sm"
        />
        <kbd className="hidden rounded border px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground sm:block">Esc</kbd>
      </div>
      <ul ref={listRef} id={listId} role="listbox" aria-label="Results" className="max-h-[min(60vh,420px)] overflow-y-auto p-2">
        {shown.length === 0 && <li className="px-3 py-8 text-center text-sm text-muted-foreground">Nothing matches “{query}”.</li>}
        {shown.map((c, i) => {
          const heading = c.group !== lastGroup ? c.group : null;
          lastGroup = c.group;
          const Icon = c.icon;
          return (
            <li key={c.id} role="presentation">
              {heading && <div className="px-3 pt-3 pb-1 text-xs font-medium text-muted-foreground first:pt-1">{heading}</div>}
              <div
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === current}
                data-index={i}
                onMouseMove={() => i !== current && setActive(i)}
                onClick={() => c.run()}
                className={cn(
                  "flex min-h-10 cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm",
                  i === current && "bg-primary/10 text-foreground",
                )}
              >
                <Icon className={cn("size-4 shrink-0", i === current ? "text-primary" : "text-muted-foreground")} />
                <span className="min-w-0 flex-1 truncate">{c.label}</span>
                {c.hint && <span className="shrink-0 text-xs text-muted-foreground">{c.hint}</span>}
                {i === current && <CornerDownLeft className="size-3.5 shrink-0 text-muted-foreground" />}
              </div>
            </li>
          );
        })}
      </ul>
      <div className="flex items-center gap-4 border-t px-4 py-2 text-xs text-muted-foreground">
        <span>
          <kbd className="font-mono">↑</kbd> <kbd className="font-mono">↓</kbd> to move
        </span>
        <span>
          <kbd className="font-mono">Enter</kbd> to open
        </span>
      </div>
    </>
  );
}

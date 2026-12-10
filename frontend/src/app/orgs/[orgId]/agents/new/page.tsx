"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CalendarCheck,
  Check,
  FilePlus2,
  Headset,
  IndianRupee,
  Sparkles,
  MessageSquareHeart,
  Target,
  UserSearch,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { AgentForm, type AgentFormValues } from "@/components/agents/agent-form";
import { PageHeader } from "@/components/shell/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap, type AgentTemplate, type AgentVersion } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useAgentTemplates } from "@/lib/queries/agents";
import { qk } from "@/lib/queries/keys";

const ICONS: Record<string, LucideIcon> = {
  sales_qualifier: Target,
  appointment_booking: CalendarCheck,
  payment_reminder: IndianRupee,
  feedback_survey: MessageSquareHeart,
  candidate_screening: UserSearch,
  customer_support: Headset,
};

export default function NewAgentPage() {
  const orgId = useOrgId()!;
  const router = useRouter();
  const qc = useQueryClient();
  // null = blank agent; a template fills the form with that starter.
  const [template, setTemplate] = useState<AgentTemplate | null>(null);

  const { data: templates, isLoading } = useAgentTemplates();

  const create = useMutation({
    mutationFn: async ({ name, config }: AgentFormValues) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents", {
          params: { path: { org_id: orgId } },
          body: { name, use_case: template?.use_case ?? "custom", config },
        }),
      ),
    onSuccess: (agent) => {
      qc.invalidateQueries({ queryKey: qk.agents.list(orgId) });
      toast.success("Agent created. Try a test call on the right.");
      router.push(`/orgs/${orgId}/agents/${agent.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  const choices: { key: string; title: string; text: string; icon: LucideIcon; value: AgentTemplate | null }[] = [
    { key: "blank", title: "Blank", text: "Write your own prompt from scratch.", icon: FilePlus2, value: null },
    ...(templates ?? []).map((t) => ({
      key: t.id,
      title: t.name,
      text: t.description,
      icon: ICONS[t.id] ?? FilePlus2,
      value: t,
    })),
  ];

  return (
    <>
      <Link
        href={`/orgs/${orgId}/agents`}
        className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" /> All agents
      </Link>
      <PageHeader
        title="New agent"
        description="Pick a starting point. Templates fill in a prompt, a first message and after-call fields; change anything before you create it."
      />
      <div className="max-w-4xl space-y-8">
        <Link
          href={`/orgs/${orgId}/agents/design`}
          className="flex items-center gap-4 rounded-2xl border border-primary/30 bg-primary/5 p-5 transition-colors outline-none hover:bg-primary/10 focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary text-primary-foreground">
            <Sparkles className="size-5" aria-hidden="true" />
          </span>
          <span className="min-w-0">
            <span className="block font-heading text-lg font-bold">Create with AI</span>
            <span className="block text-sm text-muted-foreground">
              Describe what the agent should do in your own words. We write the script and set it up for you.
            </span>
          </span>
        </Link>
        <p className="text-sm font-medium text-muted-foreground">Or start from a template</p>
        <section aria-label="Start from">
          <div role="radiogroup" aria-label="Start from" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {isLoading
              ? Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)
              : choices.map(({ key, title, text, icon: Icon, value }) => {
                  const on = (template?.id ?? "blank") === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => setTemplate(value)}
                      className={cn(
                        "relative flex gap-3 rounded-xl border bg-card p-4 text-left transition-colors outline-none hover:border-primary/40 focus-visible:ring-2 focus-visible:ring-ring",
                        on && "border-primary bg-primary/[0.04] ring-1 ring-primary",
                      )}
                    >
                      <span
                        className={cn(
                          "grid size-9 shrink-0 place-items-center rounded-lg",
                          on ? "bg-primary text-primary-foreground" : "bg-primary/10 text-primary",
                        )}
                      >
                        <Icon className="size-4" />
                      </span>
                      <span className="min-w-0 pr-5">
                        <span className="block font-semibold">{title}</span>
                        <span className="line-clamp-2 text-xs text-muted-foreground">{text}</span>
                      </span>
                      {on && <Check className="absolute top-3 right-3 size-4 text-primary" />}
                    </button>
                  );
                })}
          </div>
        </section>
        <AgentForm
          key={template?.id ?? "blank"}
          initialName={template?.name ?? ""}
          initial={template?.config as Partial<AgentVersion> | undefined}
          submitLabel="Create agent"
          saveHint="You can test it in the browser right after."
          pending={create.isPending}
          onSubmit={(v) => create.mutate(v)}
        />
      </div>
    </>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { AgentForm, type AgentFormValues } from "@/components/agents/agent-form";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap, type AgentTemplate, type AgentVersion } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

export default function NewAgentPage() {
  const orgId = useOrgId()!;
  const router = useRouter();
  const qc = useQueryClient();
  // null = blank agent; a template id fills the form with that starter.
  const [template, setTemplate] = useState<AgentTemplate | null>(null);

  const { data: templates } = useQuery({
    queryKey: ["agent-templates"],
    queryFn: async () => unwrap(await api.GET("/v1/agent-templates")),
  });

  const create = useMutation({
    mutationFn: async ({ name, config }: AgentFormValues) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents", {
          params: { path: { org_id: orgId } },
          body: { name, use_case: template?.use_case ?? "custom", config },
        }),
      ),
    onSuccess: (agent) => {
      qc.invalidateQueries({ queryKey: ["agents", orgId] });
      toast.success("Agent created");
      router.push(`/orgs/${orgId}/agents/${agent.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <PageHeader title="New agent" description="Start from a template or a blank agent. You can switch between free prompt and step-by-step flow." />
      <div className="max-w-3xl space-y-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Start from</CardTitle>
            <CardDescription>Templates fill in a prompt, a first message and after-call fields. Edit anything before saving.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button type="button" size="sm" variant={template === null ? "default" : "outline"} onClick={() => setTemplate(null)}>
              Blank
            </Button>
            {templates?.map((t) => (
              <Button key={t.id} type="button" size="sm" title={t.description} variant={template?.id === t.id ? "default" : "outline"} onClick={() => setTemplate(t)}>
                {t.name}
              </Button>
            ))}
          </CardContent>
        </Card>
        <AgentForm
          key={template?.id ?? "blank"}
          initialName={template?.name ?? ""}
          initial={template?.config as Partial<AgentVersion> | undefined}
          submitLabel="Create agent"
          pending={create.isPending}
          onSubmit={(v) => create.mutate(v)}
        />
      </div>
    </>
  );
}

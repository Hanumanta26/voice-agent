"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { AgentForm, type AgentFormValues } from "@/components/agents/agent-form";
import { PageHeader } from "@/components/shell/app-shell";
import { api, unwrap } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

export default function NewAgentPage() {
  const orgId = useOrgId()!;
  const router = useRouter();
  const qc = useQueryClient();

  const create = useMutation({
    mutationFn: async ({ name, config }: AgentFormValues) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/agents", {
          params: { path: { org_id: orgId } },
          body: { name, use_case: "custom", config },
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
      <PageHeader title="New agent" description="Prompt mode: your prompt drives the whole conversation." />
      <div className="max-w-3xl">
        <AgentForm initialName="" submitLabel="Create agent" pending={create.isPending} onSubmit={(v) => create.mutate(v)} />
      </div>
    </>
  );
}

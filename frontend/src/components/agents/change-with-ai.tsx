"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Loader2, Wand2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { DesignPreview, type Design } from "@/components/agents/design-preview";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api/client";
import { qk } from "@/lib/queries/keys";

/** Say what to change; review the AI's update; save it as a new version (the old one stays for rollback). */
export function ChangeWithAi({ orgId, agentId, nextVersion }: { orgId: string; agentId: string; nextVersion: number }) {
  const qc = useQueryClient();
  const [instruction, setInstruction] = useState("");
  const [design, setDesign] = useState<Design | null>(null);
  const [busy, setBusy] = useState<"design" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const path = { org_id: orgId, agent_id: agentId };

  async function propose(event: FormEvent) {
    event.preventDefault();
    setBusy("design");
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/agents/{agent_id}/redesign", {
      params: { path },
      body: { instruction },
    });
    setBusy(null);
    if (failed || !data) return setError(errorMessage(failed));
    setDesign(data);
  }

  async function save() {
    if (!design) return;
    setBusy("save");
    const { error: failed } = await api.PUT("/v1/orgs/{org_id}/agents/{agent_id}/config", { params: { path }, body: design.config });
    setBusy(null);
    if (failed) return setError(errorMessage(failed));
    await Promise.all([
      qc.invalidateQueries({ queryKey: qk.agents.detail(orgId, agentId) }),
      qc.invalidateQueries({ queryKey: qk.agents.versions(orgId, agentId) }),
      qc.invalidateQueries({ queryKey: qk.agents.list(orgId) }),
    ]);
    toast.success(`Saved as version ${nextVersion}.`);
    setDesign(null);
    setInstruction("");
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 font-heading text-base">
          <Wand2 className="size-4 text-primary" aria-hidden="true" /> Change with AI
        </CardTitle>
        <CardDescription>Say what to change, like “ask the budget first” or “speak more politely”.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={propose} className="flex flex-col gap-2 sm:flex-row">
          <Input
            aria-label="What to change"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            minLength={3}
            maxLength={2000}
            required
            placeholder="What should change?"
          />
          <Button type="submit" variant="outline" disabled={busy !== null || instruction.trim().length < 3}>
            {busy === "design" && <Loader2 className="animate-spin" aria-hidden="true" />}
            Suggest changes
          </Button>
        </form>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {design && (
          <div className="space-y-4 border-t pt-4">
            <DesignPreview design={design} />
            <div className="flex flex-wrap gap-2">
              <Button onClick={save} disabled={busy !== null}>
                {busy === "save" && <Loader2 className="animate-spin" aria-hidden="true" />}
                Save as version {nextVersion}
              </Button>
              <Button variant="ghost" onClick={() => setDesign(null)}>
                Discard
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

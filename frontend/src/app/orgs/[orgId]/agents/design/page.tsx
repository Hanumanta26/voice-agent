"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { DesignPreview, type Design } from "@/components/agents/design-preview";
import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";
import { qk } from "@/lib/queries/keys";

const textarea =
  "w-full rounded-lg border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

const EXAMPLES = [
  "Call people who filled our website form for flats in Pune. Ask their budget, preferred area and when they can visit, and book a site visit. Speak Hinglish.",
  "Remind customers politely that their EMI is due on the 5th, ask when they will pay, and note the date. Never threaten.",
  "Answer calls for our dental clinic, tell timings (10 am to 7 pm, closed Sunday) and book appointments.",
];

/** "Create with AI": describe the agent in plain words, review the draft, create it. */
export default function DesignAgentPage() {
  const orgId = useOrgId()!;
  const router = useRouter();
  const qc = useQueryClient();
  const [description, setDescription] = useState("");
  const [script, setScript] = useState("");
  const [answers, setAnswers] = useState("");
  const [design, setDesign] = useState<Design | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<"design" | "create" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function generate(event?: FormEvent) {
    event?.preventDefault();
    setBusy("design");
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/agent-designs", {
      params: { path: { org_id: orgId } },
      body: { description, script, answers, business_name: "" },
    });
    setBusy(null);
    if (failed || !data) return setError(errorMessage(failed));
    setDesign(data);
    setName(data.name);
  }

  async function create() {
    if (!design) return;
    setBusy("create");
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/agents", {
      params: { path: { org_id: orgId } },
      body: { name: name.trim() || design.name, use_case: "custom", config: design.config },
    });
    if (failed || !data) {
      setBusy(null);
      return setError(errorMessage(failed));
    }
    await qc.invalidateQueries({ queryKey: qk.agents.list(orgId) });
    router.push(`/orgs/${orgId}/playground?agent=${data.id}&welcome=1`);
  }

  return (
    <>
      <Link href={`/orgs/${orgId}/agents/new`} className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" /> New agent
      </Link>
      <PageHeader
        title="Create with AI"
        description="Describe the calling agent you need, in your own words. We write its script, pick the language and voice, and choose what to record from each call."
      />
      <div className="grid max-w-6xl items-start gap-6 lg:grid-cols-2">
        <form onSubmit={generate} className="space-y-5">
          <div className="space-y-1.5">
            <Label htmlFor="description">What should the agent do?</Label>
            <textarea
              id="description"
              rows={6}
              required
              minLength={10}
              maxLength={3000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Who does it call or answer, what should it ask or tell them, and in which language?"
              className={textarea}
            />
            <div className="flex flex-wrap gap-1.5">
              {EXAMPLES.map((example, i) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => setDescription(example)}
                  className="rounded-full border px-2.5 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                >
                  Example {i + 1}
                </button>
              ))}
            </div>
          </div>
          <details className="rounded-xl border p-4" open={!!script}>
            <summary className="cursor-pointer text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
              Have a call script, FAQ or price list? <span className="font-normal text-muted-foreground">(optional)</span>
            </summary>
            <textarea
              aria-label="Call script or notes"
              rows={8}
              maxLength={15000}
              value={script}
              onChange={(e) => setScript(e.target.value)}
              placeholder="Paste it here. The agent follows its order and uses only these facts."
              className={`${textarea} mt-3`}
            />
          </details>
          {!!design?.questions?.length && (
            <div className="space-y-2 rounded-xl border border-primary/30 bg-primary/5 p-4">
              <p className="text-sm font-semibold">Answer these for a better agent</p>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {design.questions.map((q) => <li key={q}>{q}</li>)}
              </ul>
              <textarea aria-label="Your answers" rows={3} value={answers} onChange={(e) => setAnswers(e.target.value)} className={textarea} />
            </div>
          )}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <Button type="submit" disabled={busy !== null || description.trim().length < 10} className="h-11 px-5">
            {busy === "design" ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Sparkles aria-hidden="true" />}
            {busy === "design" ? "Designing your agent…" : design ? "Design again" : "Design my agent"}
          </Button>
        </form>

        <Card className="lg:sticky lg:top-24">
          <CardHeader>
            <CardTitle className="font-heading text-base">{design ? "Your agent" : "Preview"}</CardTitle>
          </CardHeader>
          <CardContent>
            {design ? (
              <div className="space-y-5">
                <div className="space-y-1.5">
                  <Label htmlFor="agent-name">Name</Label>
                  <Input id="agent-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
                </div>
                <DesignPreview design={design} />
                <Button onClick={create} disabled={busy !== null} className="h-11 w-full">
                  {busy === "create" && <Loader2 className="animate-spin" aria-hidden="true" />}
                  Create and test it
                </Button>
                <p className="text-center text-xs text-muted-foreground">You can change anything later, by hand or by asking the AI.</p>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">Your agent appears here: what it says first, what it records from each call, and its full instructions.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

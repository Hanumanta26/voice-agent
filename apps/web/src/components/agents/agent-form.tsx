"use client";

import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { AnalysisFieldsEditor, type AnalysisField } from "@/components/agents/analysis-fields";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LANGUAGES, api, unwrap, type AgentConfig, type AgentVersion } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";

const fieldClass = "w-full rounded-md border bg-background px-3 py-2 text-sm";

export const STARTER_PROMPT = `You are Priya, a friendly assistant for <company>.
Your goal: <what the call should achieve>.
If the caller asks something you do not know, say a colleague will call back.`;

export const STARTER_FLOW = JSON.stringify(
  {
    flow: [
      { id: "identity", pre_id: null, pre_tag: ["start"], question: "Hi, am I speaking with {name}?", fallback_question: "Sorry, is this {name}?" },
      { id: "wrong_person", pre_id: "identity", pre_tag: ["no"], question: "Sorry for the trouble. Goodbye.", hangup: true },
      { id: "budget", pre_id: "identity", pre_tag: ["yes"], question: "Great. What monthly budget are you planning?", expected_answer: "An amount in rupees" },
      { id: "closing", pre_id: "budget", pre_tag: ["answered"], question: "Thanks {name}, our team will call you back. Goodbye!", hangup: true },
    ],
  },
  null,
  2,
);

const CALL_FLOWS: { value: AgentConfig["call_flow"]; label: string; help: string }[] = [
  { value: "ivr_ai", label: "Word for word, AI listens (recommended)", help: "Questions are spoken exactly as written; the AI reads the answers." },
  { value: "ivr", label: "Word for word, keywords only (fastest)", help: "No AI: answers are matched by keywords such as yes/no. Add a keywords map to a step for other answers." },
  { value: "ai", label: "AI rewords and listens (most natural)", help: "The AI asks each question in its own words. Slower." },
];

export const TOOLS_EXAMPLE = JSON.stringify(
  [
    {
      type: "webhook",
      name: "check_order",
      description: "Look up the status of an order",
      url: "https://your-server.example.com/orders",
      method: "POST",
      headers: { Authorization: "Bearer <secret>" },
      parameters: [{ name: "order_id", description: "The order number", type: "string", required: true }],
    },
    { type: "transfer", name: "talk_to_human", description: "Hand the caller to a person", phone: "+919876543210" },
    { type: "end_call", name: "end_call", description: "End the call when the conversation is finished" },
  ],
  null,
  2,
);

export type AgentFormValues = { name: string; config: AgentConfig };

/** Name + prompt-mode config. Saving the config creates a new agent version on the API. */
export function AgentForm({
  initialName,
  initial,
  submitLabel,
  pending,
  readOnly,
  onSubmit,
}: {
  initialName: string;
  initial?: Partial<AgentVersion> | null;
  submitLabel: string;
  pending?: boolean;
  readOnly?: boolean;
  onSubmit: (values: AgentFormValues) => void;
}) {
  const [advanced, setAdvanced] = useState(false);
  const [fields, setFields] = useState<AnalysisField[]>(initial?.analysis_fields ?? []);
  const [mode, setMode] = useState<"PROMPT" | "FLOW">(initial?.mode ?? "PROMPT");
  const [callFlow, setCallFlow] = useState<AgentConfig["call_flow"]>(initial?.call_flow ?? "ivr_ai");
  const [flowText, setFlowText] = useState(initial?.flow_graph ? JSON.stringify(initial.flow_graph, null, 2) : STARTER_FLOW);
  const [flowError, setFlowError] = useState("");
  const orgId = useOrgId()!;
  const { data: kbs } = useQuery({
    queryKey: ["kbs", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/knowledge-bases", { params: { path: { org_id: orgId } } })),
  });
  const [kbIds, setKbIds] = useState<string[]>(initial?.kb_ids ?? []);
  const [toolsText, setToolsText] = useState(initial?.tools?.length ? JSON.stringify(initial.tools, null, 2) : "");
  const [toolsError, setToolsError] = useState("");

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const text = (key: string) => String(f.get(key) ?? "").trim();
    let flow_graph: AgentConfig["flow_graph"] = null;
    if (mode === "FLOW") {
      try {
        flow_graph = JSON.parse(flowText);
        setFlowError("");
      } catch (e) {
        setFlowError(`The flow is not valid JSON: ${(e as Error).message}`);
        return;
      }
    }
    let tools: AgentConfig["tools"] = [];
    if (toolsText.trim()) {
      try {
        tools = JSON.parse(toolsText);
        setToolsError("");
      } catch (e) {
        setToolsError(`The tools are not valid JSON: ${(e as Error).message}`);
        return;
      }
    }
    onSubmit({
      name: text("name"),
      config: {
        mode,
        prompt: text("prompt"),
        flow_graph,
        call_flow: callFlow,
        first_message: text("first_message"),
        language: text("language") as AgentConfig["language"],
        stt: { provider: "deepgram", model: text("stt_model") || "nova-3" },
        llm: {
          provider: "groq",
          model: text("llm_model") || "openai/gpt-oss-20b",
          temperature: Number(text("temperature") || 0.6),
        },
        tts: { provider: "cartesia", model: text("tts_model") || "sonic-3", voice: text("voice") },
        analysis_fields: fields,
        kb_ids: kbIds,
        tools,
      },
    });
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <fieldset disabled={readOnly || pending} className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Behaviour</CardTitle>
            <CardDescription>What the agent is for and how it should talk. Saving creates a new version.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1">
              <Label htmlFor="name">Name</Label>
              <Input id="name" name="name" required maxLength={120} defaultValue={initialName} />
            </div>
            <div className="space-y-1">
              <Label>Mode</Label>
              <div className="flex gap-2">
                {(["PROMPT", "FLOW"] as const).map((m) => (
                  <Button key={m} type="button" size="sm" variant={mode === m ? "default" : "outline"} onClick={() => setMode(m)}>
                    {m === "PROMPT" ? "Free prompt" : "Step-by-step flow"}
                  </Button>
                ))}
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="prompt">{mode === "FLOW" ? "Tone and background (optional)" : "Prompt"}</Label>
              <textarea
                id="prompt"
                name="prompt"
                required={mode === "PROMPT"}
                maxLength={20000}
                rows={mode === "FLOW" ? 3 : 10}
                className={fieldClass}
                defaultValue={initial?.prompt ?? (mode === "FLOW" ? "" : STARTER_PROMPT)}
              />
            </div>
            {mode === "FLOW" && (
              <>
                <div className="space-y-1">
                  <Label htmlFor="call_flow">How the call runs</Label>
                  <select
                    id="call_flow"
                    className={`${fieldClass} h-9 py-0`}
                    value={callFlow}
                    onChange={(e) => setCallFlow(e.target.value as AgentConfig["call_flow"])}
                  >
                    {CALL_FLOWS.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                  <p className="text-xs text-muted-foreground">{CALL_FLOWS.find((c) => c.value === callFlow)?.help}</p>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="flow">Flow (JSON)</Label>
                  <textarea
                    id="flow"
                    rows={16}
                    spellCheck={false}
                    className={`${fieldClass} font-mono text-xs`}
                    value={flowText}
                    onChange={(e) => setFlowText(e.target.value)}
                  />
                  {flowError && <p className="text-xs text-destructive">{flowError}</p>}
                  <p className="text-xs text-muted-foreground">
                    Each step has an id, a question, and the pre_id of the step before it plus the pre_tag answers that lead here.
                    Use {"{name}"}-style placeholders for per-call variables. Set hangup on the last steps. A step tagged
                    &quot;default&quot; is taken when the answer is not understood.
                  </p>
                </div>
              </>
            )}
            {mode === "PROMPT" && (
            <div className="space-y-1">
              <Label htmlFor="first_message">First message</Label>
              <Input
                id="first_message"
                name="first_message"
                maxLength={1000}
                placeholder="Hello! This is Priya from Acme. Is now a good time?"
                defaultValue={initial?.first_message ?? ""}
              />
              <p className="text-xs text-muted-foreground">Spoken word for word when the call starts. If empty, the agent writes its own greeting on calls it places, and waits for the caller on browser tests and incoming calls.</p>
            </div>
            )}
            <div className="space-y-1">
              <Label htmlFor="language">Language</Label>
              <select id="language" name="language" className={`${fieldClass} h-9 py-0`} defaultValue={initial?.language ?? "en-IN"}>
                {LANGUAGES.map((l) => (
                  <option key={l.value} value={l.value}>
                    {l.label}
                  </option>
                ))}
              </select>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Voice and models</CardTitle>
            <CardDescription>Deepgram hears, Groq thinks, Cartesia speaks.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1">
              <Label htmlFor="voice">Cartesia voice id</Label>
              <Input
                id="voice"
                name="voice"
                maxLength={80}
                defaultValue={initial?.tts?.voice ?? "f786b574-daa5-4673-aa0c-cbe3e8534c02"}
              />
              <p className="text-xs text-muted-foreground">Copy a voice id from the Cartesia voice library. Pick a Hindi voice for Hindi or Hinglish.</p>
            </div>
            {!advanced && (
              <Button type="button" variant="link" className="px-0" onClick={() => setAdvanced(true)}>
                Show model settings
              </Button>
            )}
            <div className={advanced ? "grid gap-4 sm:grid-cols-2" : "hidden"}>
              <div className="space-y-1">
                <Label htmlFor="llm_model">Groq model</Label>
                <Input id="llm_model" name="llm_model" defaultValue={initial?.llm?.model ?? "openai/gpt-oss-20b"} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="temperature">Temperature</Label>
                <Input id="temperature" name="temperature" type="number" min={0} max={2} step={0.1} defaultValue={initial?.llm?.temperature ?? 0.6} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="stt_model">Deepgram model</Label>
                <Input id="stt_model" name="stt_model" defaultValue={initial?.stt?.model ?? "nova-3"} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="tts_model">Cartesia model</Label>
                <Input id="tts_model" name="tts_model" defaultValue={initial?.tts?.model ?? "sonic-3"} />
              </div>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Knowledge and tools</CardTitle>
            <CardDescription>
              Let the agent look things up in your documents, call your systems, transfer to a person or end the call.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1">
              <Label>Knowledge bases</Label>
              {kbs?.length === 0 && <p className="text-xs text-muted-foreground">Create one on the Knowledge page first.</p>}
              {kbs?.map((kb) => (
                <label key={kb.id} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={kbIds.includes(kb.id)}
                    onChange={(e) => setKbIds(e.target.checked ? [...kbIds, kb.id] : kbIds.filter((id) => id !== kb.id))}
                  />
                  {kb.name}
                </label>
              ))}
            </div>
            <div className="space-y-1">
              <Label htmlFor="tools">Tools (JSON list)</Label>
              <textarea
                id="tools"
                rows={10}
                spellCheck={false}
                className={`${fieldClass} font-mono text-xs`}
                value={toolsText}
                placeholder={TOOLS_EXAMPLE}
                onChange={(e) => setToolsText(e.target.value)}
              />
              {toolsError && <p className="text-xs text-destructive">{toolsError}</p>}
              <p className="text-xs text-muted-foreground">
                Types: webhook (we call your URL), transfer, end_call, db_lookup (read-only SELECT; owners and admins only).
                Secret values are stored encrypted and shown as ******** afterwards; leave them as they are to keep them.
              </p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">After the call</CardTitle>
            <CardDescription>
              Every call gets a summary and an outcome. Add fields to pull specific answers out of the conversation; they
              appear on the call page, in the API and in webhooks.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <AnalysisFieldsEditor value={fields} onChange={setFields} />
          </CardContent>
        </Card>
      </fieldset>

      {!readOnly && (
        <Button type="submit" disabled={pending}>
          {pending ? "Saving…" : submitLabel}
        </Button>
      )}
    </form>
  );
}

"use client";

import { Bot, Check, Library, ListChecks, Loader2, MessageSquareText, Mic2, Workflow } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";

import { AnalysisFieldsEditor, type AnalysisField } from "@/components/agents/analysis-fields";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { codeAreaClass, selectClass, textareaClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { ENGINES, LANGUAGES, REALTIME_VOICES, type AgentConfig, type AgentVersion } from "@/lib/api/client";
import { useVoices } from "@/lib/queries/agents";
import { useOrg } from "@/lib/queries/org";
import { useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useKnowledgeBases } from "@/lib/queries/knowledge";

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
    { type: "end_call", name: "finish_conversation", description: "End the call when the conversation is finished" },
  ],
  null,
  2,
);

export type AgentFormValues = { name: string; config: AgentConfig };

type Tab = "prompt" | "voice" | "knowledge" | "analysis";
const TABS: { value: Tab; label: string; icon: typeof Bot }[] = [
  { value: "prompt", label: "Prompt", icon: MessageSquareText },
  { value: "voice", label: "Voice", icon: Mic2 },
  { value: "knowledge", label: "Knowledge and tools", icon: Library },
  { value: "analysis", label: "After the call", icon: ListChecks },
];

const MODES = [
  { value: "PROMPT" as const, title: "Free prompt", text: "Describe the goal; the agent holds a natural conversation.", icon: Bot },
  { value: "FLOW" as const, title: "Step-by-step flow", text: "Fixed questions in order, branching on the answers.", icon: Workflow },
];

/**
 * Name plus the agent's config, in tabs. Every tab stays mounted (only hidden), so values typed in one tab survive
 * switching to another, and the form reads them all on submit. Saving the config creates a new agent version.
 */
export function AgentForm({
  initialName,
  initial,
  submitLabel,
  pending,
  readOnly,
  saveHint,
  onSubmit,
}: {
  initialName: string;
  initial?: Partial<AgentVersion> | null;
  submitLabel: string;
  pending?: boolean;
  readOnly?: boolean;
  saveHint?: ReactNode;
  onSubmit: (values: AgentFormValues) => void;
}) {
  const [tab, setTab] = useState<Tab>("prompt");
  const [advanced, setAdvanced] = useState(false);
  const [fields, setFields] = useState<AnalysisField[]>(initial?.analysis_fields ?? []);
  const [mode, setMode] = useState<"PROMPT" | "FLOW">(initial?.mode ?? "PROMPT");
  const [callFlow, setCallFlow] = useState<AgentConfig["call_flow"]>(initial?.call_flow ?? "ivr_ai");
  const [flowText, setFlowText] = useState(initial?.flow_graph ? JSON.stringify(initial.flow_graph, null, 2) : STARTER_FLOW);
  const [flowError, setFlowError] = useState("");
  const orgId = useOrgId()!;
  const {data: voices} = useVoices();
  const {data: org} = useOrg(orgId);
  const [customVoice,setCustomVoice] = useState(false);
  const [spokenLanguage,setSpokenLanguage] = useState(initial?.language ?? "en-IN");
  const [selectedVoice,setSelectedVoice] = useState(initial?.tts?.voice ?? "f786b574-daa5-4673-aa0c-cbe3e8534c02");
  const [engine, setEngine] = useState<AgentConfig["engine"]>(initial?.engine ?? "pipeline");
  const [realtimeVoice, setRealtimeVoice] = useState(initial?.realtime?.voice ?? "marin");
  const [vmDetect, setVmDetect] = useState(initial?.voicemail?.detect ?? true);
  const [vmAction, setVmAction] = useState<"hangup" | "leave_message">(initial?.voicemail?.action ?? "hangup");
  const listedVoices = voices?.filter(v=>v.languages.some(l=>l===spokenLanguage));
  const trial = org?.plan === "TRIAL";
  const { data: kbs } = useKnowledgeBases(orgId, !!org && !trial);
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
        setTab("prompt");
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
        setTab("knowledge");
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
          model: text("llm_model") || "openai/gpt-oss-120b",
          temperature: Number(text("temperature") || 0.6),
        },
        tts: { provider: "cartesia", model: text("tts_model") || "sonic-3", voice: text("voice") },
        engine: mode === "FLOW" ? "pipeline" : engine,
        realtime: { provider: "openai", model: initial?.realtime?.model ?? "gpt-realtime", voice: realtimeVoice },
        voicemail: {
          detect: vmDetect,
          action: vmDetect ? vmAction : "hangup",
          message: vmDetect && vmAction === "leave_message" ? text("voicemail_message") : (initial?.voicemail?.message ?? ""),
        },
        analysis_fields: fields,
        kb_ids: kbIds,
        tools,
      },
    });
  }

  // A required field on a hidden tab cannot be focused: open its tab so the browser can point at it.
  function showInvalid(event: FormEvent<HTMLFormElement>) {
    const el = event.target as HTMLInputElement;
    const panel = el.closest<HTMLElement>("[data-tab]")?.dataset.tab as Tab | undefined;
    if (panel && panel !== tab) {
      setTab(panel);
      setTimeout(() => el.reportValidity(), 0);
    }
  }

  const badges: Partial<Record<Tab, ReactNode>> = {
    knowledge: kbIds.length > 0 || toolsText.trim() ? <Dot /> : null,
    analysis: fields.length > 0 ? <span className="text-xs text-muted-foreground tabular-nums">{fields.length}</span> : null,
  };

  return (
    <form onSubmit={handleSubmit} onInvalidCapture={showInvalid}>
      <fieldset disabled={readOnly || pending} className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="name">Name</Label>
          <Input id="name" name="name" required maxLength={120} defaultValue={initialName} className="h-10 text-base" />
        </div>

        <Segmented
          label="Agent settings"
          value={tab}
          onChange={setTab}
          className="w-full flex-wrap border-0 border-b bg-transparent p-0 pb-2 [&>button]:text-[13px] [&>button]:aria-selected:bg-accent [&>button]:aria-selected:text-accent-foreground"
          options={TABS.map(({ value, label, icon: Icon }) => ({
            value,
            label: (
              <>
                <Icon className="size-4" /> {label}
              </>
            ),
            badge: badges[value],
          }))}
        />

        <Panel tab="prompt" current={tab}>
          <Field label="How it talks">
            <div className="grid gap-3 sm:grid-cols-2">
              {MODES.filter(m=>!trial || m.value === "PROMPT").map(({ value, title, text, icon: Icon }) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={mode === value}
                  onClick={() => setMode(value)}
                  className={cn(
                    "relative flex gap-3 rounded-xl border p-3.5 text-left transition-colors outline-none hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring",
                    mode === value && "border-primary bg-primary/[0.04] ring-1 ring-primary",
                  )}
                >
                  <Icon className={cn("mt-0.5 size-5 shrink-0", mode === value ? "text-primary" : "text-muted-foreground")} />
                  <span className="pr-5">
                    <span className="block text-sm font-semibold">{title}</span>
                    <span className="block text-xs text-muted-foreground">{text}</span>
                  </span>
                  {mode === value && <Check className="absolute top-3 right-3 size-4 text-primary" />}
                </button>
              ))}
            </div>
          </Field>
          <Field
            label={mode === "FLOW" ? "Tone and background (optional)" : "Prompt"}
            htmlFor="prompt"
            help={mode === "PROMPT" ? "Who the agent is, what the call should achieve, and what to do when it does not know." : undefined}
          >
            <textarea
              id="prompt"
              name="prompt"
              required={mode === "PROMPT"}
              maxLength={trial ? 4000 : 20000}
              rows={mode === "FLOW" ? 3 : 12}
              className={textareaClass}
              defaultValue={initial?.prompt ?? (mode === "FLOW" ? "" : STARTER_PROMPT)}
            />
          </Field>
          {mode === "FLOW" && (
            <>
              <Field label="How the call runs" htmlFor="call_flow" help={CALL_FLOWS.find((c) => c.value === callFlow)?.help}>
                <select
                  id="call_flow"
                  className={selectClass}
                  value={callFlow}
                  onChange={(e) => setCallFlow(e.target.value as AgentConfig["call_flow"])}
                >
                  {CALL_FLOWS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                label="Flow (JSON)"
                htmlFor="flow"
                error={flowError}
                help={
                  <>
                    Each step has an id, a question, and the pre_id of the step before it plus the pre_tag answers that lead
                    here. Use {"{name}"}-style placeholders for per-call variables. Set hangup on the last steps. A step
                    tagged &quot;default&quot; is taken when the answer is not understood.
                  </>
                }
              >
                <textarea
                  id="flow"
                  rows={18}
                  spellCheck={false}
                  className={codeAreaClass}
                  value={flowText}
                  onChange={(e) => setFlowText(e.target.value)}
                />
              </Field>
            </>
          )}
          {mode === "PROMPT" && (
            <Field
              label="First message"
              htmlFor="first_message"
              help="Spoken word for word when the call starts. If empty, the agent writes its own greeting on calls it places, and waits for the caller on browser tests and incoming calls."
            >
              <Input
                id="first_message"
                name="first_message"
                maxLength={1000}
                placeholder="Hello! This is Priya from Acme. Is now a good time?"
                defaultValue={initial?.first_message ?? ""}
              />
            </Field>
          )}
          <fieldset className="space-y-3 rounded-xl border bg-muted/35 p-4">
            <legend className="px-1 text-sm font-semibold">Answering machines</legend>
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4 accent-primary"
                checked={vmDetect}
                onChange={(e) => setVmDetect(e.target.checked)}
              />
              <span>
                Detect voicemail and operator announcements on calls the agent places
                <span className="block text-xs text-muted-foreground">
                  For example &quot;the number you are calling is switched off&quot; or &quot;leave a message after the
                  beep&quot;. Campaigns call these contacts again later.
                </span>
              </span>
            </label>
            {vmDetect && (
              <Field label="When a machine answers" htmlFor="voicemail_action">
                <select
                  id="voicemail_action"
                  className={selectClass}
                  value={vmAction}
                  onChange={(e) => setVmAction(e.target.value as typeof vmAction)}
                >
                  <option value="hangup">Hang up at once</option>
                  <option value="leave_message">Leave a message after the beep</option>
                </select>
              </Field>
            )}
            {vmDetect && vmAction === "leave_message" && (
              <Field
                label="Message to leave"
                htmlFor="voicemail_message"
                help="Spoken word for word, then the agent hangs up. {name}-style placeholders work."
              >
                <textarea
                  id="voicemail_message"
                  name="voicemail_message"
                  rows={3}
                  required
                  maxLength={500}
                  className={textareaClass}
                  placeholder="Hi {name}, this is Priya from Acme about your order. Please call us back on 98450 12345."
                  defaultValue={initial?.voicemail?.message ?? ""}
                />
              </Field>
            )}
          </fieldset>
        </Panel>

        <Panel tab="voice" current={tab}>
          <Field label="Voice engine" htmlFor="engine" help={mode === "FLOW" ? "Step-by-step flows use the standard engine." : ENGINES.find((e) => e.value === engine)?.hint}>
            <select id="engine" className={selectClass} value={mode === "FLOW" ? "pipeline" : engine} disabled={mode === "FLOW"} onChange={(e) => setEngine(e.target.value as AgentConfig["engine"])}>
              {ENGINES.map((e) => <option key={e.value} value={e.value}>{e.label}</option>)}
            </select>
          </Field>
          {engine === "realtime" && mode !== "FLOW" && (
            <Field label="Speech-to-speech voice" htmlFor="realtime_voice">
              <select id="realtime_voice" className={selectClass} value={realtimeVoice} onChange={(e) => setRealtimeVoice(e.target.value as typeof realtimeVoice)}>
                {REALTIME_VOICES.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
              </select>
            </Field>
          )}
          <p className="text-sm text-muted-foreground">
            {engine === "realtime" && mode !== "FLOW"
              ? "The language below still sets how the agent speaks. The voice below is used on the standard engine."
              : "Deepgram hears, Groq thinks, Cartesia speaks."}
          </p>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Language" htmlFor="language">
              <select id="language" name="language" className={selectClass} value={spokenLanguage} onChange={e=>{setSpokenLanguage(e.target.value); if (voices?.some(v=>v.id===selectedVoice && !v.languages.some(l=>l===e.target.value))) setSelectedVoice("f786b574-daa5-4673-aa0c-cbe3e8534c02");}}>
                {LANGUAGES.map((l) => (
                  <option key={l.value} value={l.value}>
                    {l.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              label="Cartesia voice"
              htmlFor="voice"
              help="Choose a voice for this agent."
            >
              {org?.plan !== "TRIAL" && <label className="block text-xs"><input type="checkbox" checked={customVoice} onChange={e=>setCustomVoice(e.target.checked)}/> Enter a custom voice ID</label>}
              {customVoice ? <Input
                id="voice"
                name="voice"
                maxLength={80}
                className="font-mono text-xs"
                defaultValue={initial?.tts?.voice ?? ""}
              /> : <select id="voice" name="voice" className={selectClass} value={selectedVoice} onChange={e=>setSelectedVoice(e.target.value)}>
                {initial?.tts?.voice && !voices?.some(v=>v.id===initial.tts?.voice) && <option value={initial.tts.voice}>Current voice</option>}
                {(listedVoices?.length ? listedVoices : [{id:"f786b574-daa5-4673-aa0c-cbe3e8534c02",name:"Platform default"}]).map(v=><option key={v.id} value={v.id}>{v.name}</option>)}
              </select>}
              {!customVoice && listedVoices?.find(v=>v.id===selectedVoice)?.samples?.[spokenLanguage] &&
                <audio controls className="max-w-full" src={listedVoices.find(v=>v.id===selectedVoice)?.samples?.[spokenLanguage]}/>}
            </Field>
          </div>
          <div className="rounded-xl border">
            <button
              type="button"
              aria-expanded={advanced}
              onClick={() => setAdvanced(!advanced)}
              className="flex min-h-11 w-full items-center justify-between rounded-xl px-4 py-3 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Model settings
              <span className="text-xs font-normal text-muted-foreground">{advanced ? "Hide" : "Show"}</span>
            </button>
            <div className={advanced ? "grid gap-4 border-t p-4 sm:grid-cols-2" : "hidden"}>
              <Field label="Groq model" htmlFor="llm_model">
                <Input readOnly={trial} id="llm_model" name="llm_model" defaultValue={initial?.llm?.model ?? "openai/gpt-oss-120b"} />
              </Field>
              <Field label="Temperature" htmlFor="temperature" help="Lower is steadier, higher is more varied.">
                <Input
                  id="temperature"
                  name="temperature"
                  type="number"
                  min={0}
                  max={2}
                  step={0.1}
                  defaultValue={initial?.llm?.temperature ?? 0.6}
                />
              </Field>
              <Field label="Deepgram model" htmlFor="stt_model">
                <Input readOnly={trial} id="stt_model" name="stt_model" defaultValue={initial?.stt?.model ?? "nova-3"} />
              </Field>
              <Field label="Cartesia model" htmlFor="tts_model">
                <Input readOnly={trial} id="tts_model" name="tts_model" defaultValue={initial?.tts?.model ?? "sonic-3"} />
              </Field>
            </div>
          </div>
        </Panel>

        <Panel tab="knowledge" current={tab}>
          {trial ? <p className="text-sm text-muted-foreground">Knowledge bases require a customer workspace. Trials can use the end-call tool.</p> : <Field label="Knowledge bases" help="The agent searches these when a caller asks something the prompt does not cover.">
            {kbs?.length === 0 ? (
              <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
                No knowledge bases yet.{" "}
                <Link href={`/orgs/${orgId}/knowledge`} className="font-medium text-primary hover:underline">
                  Create one
                </Link>
              </p>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2">
                {kbs?.map((kb) => {
                  const on = kbIds.includes(kb.id);
                  return (
                    <label
                      key={kb.id}
                      className={cn(
                        "flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-2.5 text-sm transition-colors hover:bg-muted/50 has-focus-visible:ring-2 has-focus-visible:ring-ring",
                        on && "border-primary bg-primary/[0.04]",
                      )}
                    >
                      <input
                        type="checkbox"
                        className="size-4 accent-primary"
                        checked={on}
                        onChange={(e) => setKbIds(e.target.checked ? [...kbIds, kb.id] : kbIds.filter((id) => id !== kb.id))}
                      />
                      <Library className="size-4 text-muted-foreground" />
                      <span className="truncate font-medium">{kb.name}</span>
                    </label>
                  );
                })}
              </div>
            )}
          </Field>}
          {trial ? <label className="flex items-center gap-2"><input type="checkbox" checked={!!toolsText.trim()}
            onChange={e=>setToolsText(e.target.checked ? JSON.stringify([{type:"end_call",name:"finish_conversation",description:"End the call after saying goodbye."}]) : "")}/> Allow the agent to end the call</label> : <Field
            label="Tools (JSON list)"
            htmlFor="tools"
            error={toolsError}
            help="Types: webhook (we call your URL), transfer, end_call, db_lookup (read-only SELECT; owners and admins only). Secret values are stored encrypted and shown as ******** afterwards; leave them as they are to keep them."
          >
            <textarea
              id="tools"
              rows={14}
              spellCheck={false}
              className={codeAreaClass}
              value={toolsText}
              placeholder={TOOLS_EXAMPLE}
              onChange={(e) => setToolsText(e.target.value)}
            />
          </Field>}
        </Panel>

        <Panel tab="analysis" current={tab}>
          <p className="text-sm text-muted-foreground">
            Every call gets a summary and an outcome. Add fields to pull specific answers out of the conversation; they appear
            on the call page, in the API and in webhooks.
          </p>
          <AnalysisFieldsEditor value={fields} onChange={setFields} />
        </Panel>
      </fieldset>

      {!readOnly && (
        <div className="sticky bottom-0 z-10 mt-6 flex flex-wrap items-center justify-between gap-3 border-t bg-background/90 py-3 backdrop-blur">
          <span className="text-sm text-muted-foreground">{saveHint}</span>
          <Button type="submit" size="lg" disabled={pending}>
            {pending && <Loader2 className="animate-spin" />}
            {pending ? "Saving…" : submitLabel}
          </Button>
        </div>
      )}
    </form>
  );
}

function Panel({ tab, current, children }: { tab: Tab; current: Tab; children: ReactNode }) {
  return (
    <Card data-tab={tab} role="tabpanel" className={tab !== current ? "hidden" : undefined}>
      <CardContent className="space-y-5">{children}</CardContent>
    </Card>
  );
}

function Field({
  label,
  htmlFor,
  help,
  error,
  children,
}: {
  label: string;
  htmlFor?: string;
  help?: ReactNode;
  error?: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {error && <p className="text-xs font-medium text-destructive">{error}</p>}
      {help && <p className="text-xs leading-relaxed text-muted-foreground">{help}</p>}
    </div>
  );
}

function Dot() {
  return <span className="size-1.5 rounded-full bg-primary" aria-label="in use" />;
}

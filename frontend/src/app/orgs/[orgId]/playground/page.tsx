"use client";
import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AudioLines, Bot, PartyPopper, Plus, SlidersHorizontal } from "lucide-react";
import { CallMyPhone } from "@/components/agents/call-my-phone";
import { TestCall } from "@/components/agents/test-call";
import { TrialBalance } from "@/components/agents/trial-balance";
import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ENGINES, LANGUAGES, REALTIME_VOICES, type Schemas } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { useAgents, useVoices } from "@/lib/queries/agents";
import { useCall, useCalls } from "@/lib/queries/calls";
import { useOrg } from "@/lib/queries/org";
import { selectClass } from "@/components/ui/fields";

function Comparison({ orgId, id }: { orgId: string; id: string }) {
  const { data: call } = useCall(orgId, id);
  const [rating, setRating] = useState<number>(() =>
    typeof window === "undefined" ? 0 : Number(localStorage.getItem("rating:" + id)),
  );
  if (!call) return null;
  return (
    <article className="surface space-y-4 p-5 text-sm">
      <h3 className="text-base font-semibold">
        {call.agent_name} · {new Date(call.created_at).toLocaleTimeString()}
      </h3>
      {call.metrics ? (
        <dl className="grid grid-cols-2 gap-3 rounded-xl bg-muted/60 p-4 text-sm [&_dd]:font-semibold [&_dd]:tabular-nums [&_dt]:text-xs [&_dt]:text-muted-foreground">
          {Object.entries({
            "Average reply": call.metrics.avg_reply_ms,
            "95th percentile": call.metrics.p95_reply_ms,
            "First model token": call.metrics.avg_llm_ttft_ms,
            "First voice audio": call.metrics.avg_tts_ttfb_ms,
          }).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v == null ? "—" : Math.round(v) + " ms"}</dd>
            </div>
          ))}
          <div>
            <dt>Interruptions</dt>
            <dd>{call.metrics.interruptions}</dd>
          </div>
        </dl>
      ) : (
        <p>Performance measurements are unavailable.</p>
      )}
      <p>{call.result?.summary || (call.analyzed_at ? "No summary recorded." : "Preparing summary…")}</p>
      <details>
        <summary className="mb-2 font-medium text-primary">Transcript ({call.transcript.length})</summary>
        {call.transcript.map((t, i) => (
          <p key={i}>
            <strong>{t.role}</strong> {t.text}
          </p>
        ))}
      </details>
      <Link href={`/orgs/${orgId}/calls/${id}`} className="inline-block font-medium text-primary hover:underline">Review call →</Link>
      <label className="flex items-center gap-3 text-sm">
        Rating{" "}
        <select
          aria-label="Call rating"
          className={`${selectClass} max-w-28`}
          value={rating}
          onChange={(e) => {
            const value = Number(e.target.value);
            setRating(value);
            localStorage.setItem("rating:" + id, String(value));
          }}
        >
          <option value={0}>Unrated</option>
          {[1, 2, 3, 4, 5].map((n) => (
            <option key={n} value={n}>
              {n} / 5
            </option>
          ))}
        </select>
      </label>
    </article>
  );
}

export default function Playground() {
  const orgId = useOrgId()!;
  const role = useMyRole(orgId);
  const canTest = canBuildAgents(role);
  const { data: workspace } = useOrg(orgId);
  const agentQuery = useAgents(orgId);
  const voiceQuery = useVoices();
  const { data: calls } = useCalls(orgId);
  const params = useSearchParams();
  // Arriving from the setup form: the agent it just built is selected, with a word on what to do next.
  const [selected, setSelected] = useState(() => params.get("agent") ?? "");
  const welcome = params.get("welcome") === "1";
  const [languageOverride, setLanguageOverride] = useState<NonNullable<Schemas["CallOverrides"]["language"]> | "">("");
  const [voiceOverride, setVoiceOverride] = useState("");
  const [engineOverride, setEngineOverride] = useState<Schemas["CallOverrides"]["engine"] | "">("");
  const [realtimeVoice, setRealtimeVoice] = useState<Schemas["CallOverrides"]["realtime_voice"] | "">("");
  const agents = agentQuery.data?.filter((a) => a.current_version);
  const agent = agents?.find((a) => a.id === selected) ?? agents?.[0];
  const language = languageOverride || agent?.current_version?.language || "en-IN";
  const engine = engineOverride || agent?.current_version?.engine || "pipeline";
  const available = voiceQuery.data?.filter((v) => v.languages.some((supported) => supported === language)) ?? [];
  const voice = available.find((v) => v.id === voiceOverride);
  const savedVoice = available.find((v) => v.id === agent?.current_version?.tts.voice);
  const fallbackVoice = !savedVoice && (languageOverride || workspace?.plan === "TRIAL") ? available[0] : undefined;
  const selectedVoice = voice ?? fallbackVoice ?? savedVoice;
  const recent = calls?.filter((c) => c.direction === "WEB" && c.ended_at).slice(0, 2) ?? [];
  return (
    <>
      <PageHeader title="Playground" description="Test a conversation in your browser and compare transcripts and response times." />
      <TrialBalance orgId={orgId} />
      {welcome && agent && (
        <div role="status" className="mb-5 flex items-start gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4 text-sm">
          <PartyPopper className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
          <p>
            <span className="font-semibold">Your {agent.name.toLowerCase()} agent{workspace ? ` for ${workspace.name}` : ""} is ready.</span>{" "}
            Press <span className="font-medium">Start test call</span> and talk to it the way your customers would. You can change what it says
            anytime in <Link href={`/orgs/${orgId}/agents/${agent.id}`} className="font-medium text-primary underline-offset-4 hover:underline">Agents</Link>.
          </p>
        </div>
      )}
      {!agentQuery.data && agentQuery.isError ? (
        <LoadError title="Agents couldn’t load." retry={() => void agentQuery.refetch()} />
      ) : !agents || !role ? (
        <Skeleton className="h-64 rounded-xl" />
      ) : !canTest ? (
        <EmptyState icon={AudioLines} title="Test calls require a build role" description="Owners, admins and builders can start test calls." />
      ) : !agent ? (
        <EmptyState
          icon={Bot}
          title={agentQuery.data?.length ? "No saved agent versions" : "Create an agent to start testing"}
          description={agentQuery.data?.length ? "Open an agent and save a version to make it available here." : "Choose a template and save your agent before starting a browser call."}
          action={agentQuery.data?.length
            ? <Link className={buttonVariants()} href={`/orgs/${orgId}/agents`}>Open agents</Link>
            : <Link className={buttonVariants()} href={`/orgs/${orgId}/agents/new`}><Plus /> New agent</Link>}
        />
      ) : (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(320px,1fr)_minmax(0,1.75fr)]">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 font-semibold"><SlidersHorizontal className="size-4 text-primary" /> Call setup</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2 xl:grid-cols-1">
              <label className="grid min-w-0 gap-1.5 font-medium">
                Agent
                <select className={selectClass} value={agent.id} onChange={(e) => {
                  setSelected(e.target.value);
                  setLanguageOverride("");
                  setVoiceOverride("");
                  setEngineOverride("");
                  setRealtimeVoice("");
                }}>
                  {agents.map((a) => <option value={a.id} key={a.id}>{a.name}</option>)}
                </select>
              </label>
              <label className="grid min-w-0 gap-1.5 font-medium">
                Voice engine
                <select className={selectClass} value={engineOverride ?? ""} onChange={(e) => setEngineOverride(e.target.value as typeof engineOverride)}>
                  <option value="">Agent default · {ENGINES.find((x) => x.value === (agent.current_version?.engine ?? "pipeline"))?.label}</option>
                  {ENGINES.map((x) => (
                    <option key={x.value} value={x.value} disabled={x.value === "realtime" && agent.current_version?.mode === "FLOW"}>
                      {x.label}
                    </option>
                  ))}
                </select>
                <span className="text-xs font-normal text-muted-foreground">{ENGINES.find((x) => x.value === engine)?.hint}</span>
              </label>
              {engine === "realtime" && (
                <label className="grid min-w-0 gap-1.5 font-medium">
                  Speech-to-speech voice
                  <select className={selectClass} value={realtimeVoice || agent.current_version?.realtime?.voice || "marin"} onChange={(e) => setRealtimeVoice(e.target.value as typeof realtimeVoice)}>
                    {REALTIME_VOICES.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
                  </select>
                </label>
              )}
              <label className="grid min-w-0 gap-1.5 font-medium">
                Language
                <select className={selectClass} value={languageOverride} onChange={(e) => {
                  setLanguageOverride(e.target.value as typeof languageOverride);
                  setVoiceOverride("");
                }}>
                  <option value="">Agent default · {LANGUAGES.find(l => l.value === agent.current_version?.language)?.label ?? agent.current_version?.language}</option>
                  {LANGUAGES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
                </select>
              </label>
              {engine !== "realtime" && <label className="grid min-w-0 gap-1.5 font-medium">
                Voice
                <select className={selectClass} value={voice?.id ?? ""} onChange={(e) => setVoiceOverride(e.target.value)} disabled={!available.length}>
                  <option value="">{fallbackVoice ? `Auto · ${fallbackVoice.name}` : savedVoice ? `Agent default · ${savedVoice.name}` : "Agent default"}</option>
                  {available.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
                </select>
              </label>}
              {engine !== "realtime" && voiceQuery.isError && !voiceQuery.data && <div className="sm:col-span-2 xl:col-span-1"><LoadError title="Voice options couldn’t load." retry={() => void voiceQuery.refetch()} /></div>}
              {engine !== "realtime" && selectedVoice?.samples?.[language] && <audio className="w-full sm:col-span-2 xl:col-span-1" aria-label="Voice preview" controls src={selectedVoice.samples[language]} />}
            </CardContent>
          </Card>
          <TestCall orgId={orgId} agentId={agent.id} overrides={{
            language: languageOverride || undefined,
            voice: engine === "realtime" ? undefined : (voice ?? fallbackVoice)?.id,
            engine: engineOverride || undefined,
            realtime_voice: engine === "realtime" ? realtimeVoice || undefined : undefined,
          }} />
          <div className="max-w-2xl xl:col-span-2"><CallMyPhone orgId={orgId} agentId={agent.id} /></div>
        </div>
      )}
      {!!recent.length && (
        <section className="mt-8">
          <h2 className="mb-3 text-xl font-semibold">Recent browser calls</h2>
          <div className="grid gap-4 md:grid-cols-2">
            {recent.map((c) => (
              <Comparison key={c.id} orgId={orgId} id={c.id} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}

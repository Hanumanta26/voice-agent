"use client";
import { useState } from "react";
import Link from "next/link";
import { TestCall } from "@/components/agents/test-call";
import { TrialBalance } from "@/components/agents/trial-balance";
import { PageHeader } from "@/components/shell/app-shell";
import { LANGUAGES, type Schemas } from "@/lib/api/client";
import { useOrgId } from "@/lib/hooks";
import { useAgents, useVoices } from "@/lib/queries/agents";
import { useCall, useCalls } from "@/lib/queries/calls";
import { selectClass } from "@/components/ui/fields";

function Comparison({ orgId, id }: { orgId: string; id: string }) {
  const { data: call } = useCall(orgId, id);
  const [rating, setRating] = useState<number>(() =>
    typeof window === "undefined" ? 0 : Number(localStorage.getItem("rating:" + id)),
  );
  if (!call) return null;
  return (
    <article className="space-y-3 rounded-xl border p-4">
      <h3 className="font-semibold">
        {call.agent_name} · {new Date(call.created_at).toLocaleTimeString()}
      </h3>
      {call.metrics ? (
        <dl className="grid grid-cols-2 gap-1 text-sm">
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
        <summary>Transcript ({call.transcript.length})</summary>
        {call.transcript.map((t, i) => (
          <p key={i}>
            <strong>{t.role}</strong> {t.text}
          </p>
        ))}
      </details>
      <label>
        Rating{" "}
        <select
          aria-label="Call rating"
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
  const { data: agents } = useAgents(orgId);
  const { data: voices } = useVoices();
  const { data: calls } = useCalls(orgId);
  const [selected, setSelected] = useState("");
  const [language, setLanguage] = useState<NonNullable<Schemas["CallOverrides"]["language"]>>("en-IN");
  const [voice, setVoice] = useState("");
  const agentId = selected || agents?.[0]?.id;
  const available = voices?.filter((v) => v.languages.includes(language)) ?? [];
  const current = available.find((v) => v.id === voice) || available[0];
  const recent = calls?.filter((c) => c.direction === "WEB" && c.ended_at).slice(0, 2) ?? [];
  return (
    <>
      <PageHeader title="Playground" description="Try your agent, then compare its conversations." />
      <TrialBalance orgId={orgId} />
      <div className="grid gap-6 md:grid-cols-[minmax(200px,1fr)_2fr]">
        <section className="space-y-4 rounded-xl border p-5">
          <label className="block">
            Agent
            <select
              className={selectClass}
              value={agentId ?? ""}
              onChange={(e) => setSelected(e.target.value)}
            >
              {agents?.map((a) => (
                <option value={a.id} key={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
          <Link href={`/orgs/${orgId}/agents/new`} className="text-sm text-primary">
            Create from a template
          </Link>
          <label className="block">
            Language
            <select
              className={selectClass}
              value={language}
              onChange={(e) => setLanguage(e.target.value as typeof language)}
            >
              {LANGUAGES.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Voice
            <select
              className={selectClass}
              value={current?.id ?? ""}
              onChange={(e) => setVoice(e.target.value)}
            >
              {available.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>
          {current?.samples?.[language] && <audio controls src={current.samples[language]} />}
        </section>
        {agentId && <TestCall orgId={orgId} agentId={agentId} overrides={{ language, voice: current?.id }} />}
      </div>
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

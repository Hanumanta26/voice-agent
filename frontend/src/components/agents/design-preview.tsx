"use client";

import { ListChecks, MessageSquareQuote, Sparkles } from "lucide-react";

import { LANGUAGES, type Schemas } from "@/lib/api/client";
import { useVoices } from "@/lib/queries/agents";

export type Design = Schemas["DesignOut"];

/** What an AI-designed agent will do, for the owner to read before saving it. */
export function DesignPreview({ design }: { design: Design }) {
  const { data: voices } = useVoices();
  const c = design.config;
  const language = LANGUAGES.find((l) => l.value === c.language)?.label ?? c.language;
  const voice = voices?.find((v) => v.id === c.tts?.voice)?.name;
  return (
    <div className="space-y-5 text-sm">
      <p className="flex gap-2 leading-relaxed">
        <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
        {design.summary}
      </p>
      {!!design.changes?.length && (
        <div>
          <h3 className="mb-1.5 font-semibold">What changed</h3>
          <ul className="list-disc space-y-1 pl-5">
            {design.changes.map((change) => <li key={change}>{change}</li>)}
          </ul>
        </div>
      )}
      <div className="rounded-xl border bg-muted/40 p-4">
        <h3 className="mb-1.5 flex items-center gap-2 font-semibold">
          <MessageSquareQuote className="size-4 text-primary" aria-hidden="true" /> First thing it says
        </h3>
        <p className="italic">“{c.first_message || "Waits for the caller to speak."}”</p>
        <p className="mt-2 text-xs text-muted-foreground">
          {language}
          {voice ? ` · ${voice}'s voice` : ""}
          {c.tools?.some((t) => t.type === "end_call") ? " · ends the call itself when done" : ""}
        </p>
      </div>
      {!!c.analysis_fields?.length && (
        <div>
          <h3 className="mb-1.5 flex items-center gap-2 font-semibold">
            <ListChecks className="size-4 text-primary" aria-hidden="true" /> Recorded from every call
          </h3>
          <ul className="grid gap-1.5 sm:grid-cols-2">
            {c.analysis_fields.map((f) => (
              <li key={f.name} className="rounded-lg border px-3 py-2">
                <span className="font-mono text-xs">{f.name}</span>
                <span className="block text-xs text-muted-foreground">
                  {f.description}
                  {f.type === "enum" && f.options?.length ? ` (${f.options.join(", ")})` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <details className="rounded-xl border p-4">
        <summary className="cursor-pointer font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">
          Full instructions the agent follows
        </summary>
        <pre className="mt-3 max-h-96 overflow-auto font-sans text-xs leading-relaxed whitespace-pre-wrap">{c.prompt}</pre>
      </details>
    </div>
  );
}

"use client";

import { useState, type FormEvent } from "react";

import { AnalysisFieldsEditor, type AnalysisField } from "@/components/agents/analysis-fields";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LANGUAGES, type AgentConfig, type AgentVersion } from "@/lib/api/client";

const fieldClass = "w-full rounded-md border bg-background px-3 py-2 text-sm";

export const STARTER_PROMPT = `You are Priya, a friendly assistant for <company>.
Your goal: <what the call should achieve>.
If the caller asks something you do not know, say a colleague will call back.`;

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
  initial?: AgentVersion | null;
  submitLabel: string;
  pending?: boolean;
  readOnly?: boolean;
  onSubmit: (values: AgentFormValues) => void;
}) {
  const [advanced, setAdvanced] = useState(false);
  const [fields, setFields] = useState<AnalysisField[]>(initial?.analysis_fields ?? []);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const text = (key: string) => String(f.get(key) ?? "").trim();
    onSubmit({
      name: text("name"),
      config: {
        mode: "PROMPT",
        prompt: text("prompt"),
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
              <Label htmlFor="prompt">Prompt</Label>
              <textarea
                id="prompt"
                name="prompt"
                required
                maxLength={20000}
                rows={10}
                className={fieldClass}
                defaultValue={initial?.prompt ?? STARTER_PROMPT}
              />
            </div>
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
                defaultValue={initial?.tts.voice ?? "f786b574-daa5-4673-aa0c-cbe3e8534c02"}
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
                <Input id="llm_model" name="llm_model" defaultValue={initial?.llm.model ?? "openai/gpt-oss-20b"} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="temperature">Temperature</Label>
                <Input id="temperature" name="temperature" type="number" min={0} max={2} step={0.1} defaultValue={initial?.llm.temperature ?? 0.6} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="stt_model">Deepgram model</Label>
                <Input id="stt_model" name="stt_model" defaultValue={initial?.stt.model ?? "nova-3"} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="tts_model">Cartesia model</Label>
                <Input id="tts_model" name="tts_model" defaultValue={initial?.tts.model ?? "sonic-3"} />
              </div>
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

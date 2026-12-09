"use client";
import Script from "next/script";
import { useEffect, useState, type FormEvent } from "react";
import { LiveKitRoom, RoomAudioRenderer } from "@livekit/components-react";
import { InCall } from "@/components/agents/test-call";
import { Button } from "@/components/ui/button";
import { errorMessage, type Schemas } from "@/lib/api/client";

export function DemoCall({ options }: { options: Schemas["PublicOptions"] }) {
  const [call, setCall] = useState<Schemas["TestCallOut"]>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const res = await fetch("/demo/call", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          agent_id: form.get("agent"),
          turnstile_token: form.get("cf-turnstile-response"),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(errorMessage(data));
      setCall(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Demo unavailable.");
    } finally {
      setPending(false);
      setAttempt((n) => n + 1);
    }
  }
  if (call)
    return (
      <LiveKitRoom
        serverUrl={call.livekit_url}
        token={call.token}
        connect
        audio
        video={false}
        onDisconnected={() => setCall(undefined)}
        onError={(e) => {
          setError(e.message);
          setCall(undefined);
        }}
      >
        <RoomAudioRenderer />
        <InCall limit={call.max_duration_s} />
      </LiveKitRoom>
    );
  return (
    <form onSubmit={start} className="space-y-4">
      <label>
        Demo agent{" "}
        <select name="agent">
          {options.agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
      </label>
      <p>Your microphone audio is processed by AI providers. The demo saves a transcript for one day.</p>
      <Challenge key={attempt} siteKey={options.site_key} />
      {error && <p role="alert">{error}</p>}
      <Button disabled={pending}>Start one-minute call</Button>
    </form>
  );
}

function Challenge({ siteKey }: { siteKey: string }) {
  const [node, setNode] = useState<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const widget = (
      window as Window & {
        turnstile?: {
          render: (el: HTMLElement, options: { sitekey: string }) => string;
          remove: (id: string) => void;
        };
      }
    ).turnstile;
    if (!ready || !widget || !node) return;
    const id = widget.render(node, { sitekey: siteKey });
    return () => widget.remove(id);
  }, [node, ready, siteKey]);
  return (
    <>
      <Script
        src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
        onReady={() => setReady(true)}
      />
      <div ref={setNode} />
    </>
  );
}

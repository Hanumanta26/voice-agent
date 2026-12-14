"use client";

import { useEffect, useRef, useState } from "react";

import { VoiceCall, type CallLine, type CallState } from "@/lib/voice/voice-call";

/** Runs one call with the voice runtime for as long as the component is mounted. */
export function useVoiceCall({ url, token, onEnded }: { url: string; token: string; onEnded?: (reason: string) => void }) {
  const [state, setState] = useState<CallState>("connecting");
  const [lines, setLines] = useState<CallLine[]>([]);
  const [levels, setLevels] = useState({ mic: 0, agent: 0 });
  const [muted, setMutedState] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const call = useRef<VoiceCall | null>(null);
  const ended = useRef(onEnded);
  useEffect(() => {
    ended.current = onEnded;
  }, [onEnded]);

  useEffect(() => {
    const c = new VoiceCall({
      onState: setState,
      // A line with a key already shown grows in place (live transcript); a new key is a new line.
      onLine: (line) =>
        setLines((all) => {
          const at = all.findIndex((l) => l.key === line.key);
          if (at === -1) return [...all, line];
          const next = all.slice();
          next[at] = { ...line, at: all[at].at };
          return next;
        }),
      onLevels: (mic, agent) => setLevels({ mic, agent }),
      onError: setError,
      onEnded: (reason) => ended.current?.(reason),
    });
    call.current = c;
    void c.start(url, token);
    return () => c.dispose();
  }, [url, token]);

  return {
    state,
    lines,
    levels,
    muted,
    error,
    setMuted: (value: boolean) => {
      setMutedState(value);
      call.current?.setMuted(value);
    },
    hangup: () => call.current?.hangup(),
  };
}

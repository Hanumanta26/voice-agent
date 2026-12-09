"use client";

import Link from "next/link";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api/client";

// Bar heights for the decorative waveform (percent of the strip).
const WAVE = [18, 32, 54, 40, 72, 58, 88, 64, 46, 80, 96, 70, 52, 84, 60, 38, 66, 90, 74, 48, 30, 56, 42, 24, 36, 20];

const POINTS = [
  ["Talks in Hindi, English and Hinglish", "Natural voices, replies in under a second."],
  ["Calls whole lists for you", "Calling hours, retries and the do-not-call list handled."],
  ["Every call written up", "Transcript, summary and the answers you asked for."],
];

export default function LoginPage({ signup, google, message }: { signup: boolean; google: boolean; message: string }) {
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
    });
    if (res.ok) {
      // Full reload on purpose: starts the app clean with the new session.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/";
      return;
    }
    setError(errorMessage(await res.json().catch(() => null)));
    setPending(false);
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="flex flex-col px-6 py-8 sm:px-12">
        <Logo />
        <div className="flex flex-1 items-center">
          <div className="mx-auto w-full max-w-sm py-12">
            <h1 className="font-heading text-3xl font-extrabold tracking-tight">Sign in</h1>
            <p className="mt-2 text-sm text-muted-foreground">{signup ? "Start a free trial with Google, or sign in to your workspace." : "Sign in to your workspace."}</p>
            {google && (
              <a href="/api/auth/google/start" className="mt-5 block rounded-lg border p-3 text-center font-semibold">Continue with Google</a>
            )}
            {message && <p role="alert" className="mt-3">{message}</p>}
            <form onSubmit={onSubmit} className="mt-8 space-y-5">
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input id="email" name="email" type="email" autoComplete="email" required autoFocus className="h-11" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="password">Password</Label>
                <div className="relative">
                  <Input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    className="h-11 pr-11"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    className="absolute top-1/2 right-1 grid size-9 -translate-y-1/2 place-items-center rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                  </button>
                </div>
              </div>
              {error && (
                <Alert variant="destructive" role="alert">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <Button type="submit" size="lg" className="h-11 w-full" disabled={pending}>
                {pending && <Loader2 className="animate-spin" />}
                {pending ? "Signing in…" : "Sign in"}
              </Button>
            </form>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">{signup ? "Sign up with Google for a 15-minute trial." : "Ask your organization owner for access."} <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link></p>
      </div>

      <aside className="relative hidden overflow-hidden bg-[#111418] text-white lg:flex lg:flex-col lg:justify-between lg:p-12">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-40 -right-40 size-[520px] rounded-full bg-primary/30 blur-3xl"
        />
        <div className="relative">
          <p className="text-sm font-medium text-white/60">AI phone agents</p>
          <h2 className="mt-3 max-w-md font-heading text-4xl leading-tight font-extrabold tracking-tight">
            Agents that pick up, talk and follow up.
          </h2>
        </div>

        <div aria-hidden="true" className="relative flex h-40 items-center gap-1.5">
          {WAVE.map((h, i) => (
            <span
              key={i}
              className="w-2 flex-1 rounded-full bg-gradient-to-t from-primary to-[#ff8a65] motion-safe:animate-pulse"
              style={{ height: `${h}%`, animationDelay: `${(i % 7) * 140}ms`, animationDuration: "1.8s" }}
            />
          ))}
        </div>

        <ul className="relative grid gap-5">
          {POINTS.map(([title, text]) => (
            <li key={title} className="flex gap-3">
              <span className="mt-1.5 size-2 shrink-0 rounded-full bg-primary" />
              <span>
                <span className="block font-semibold">{title}</span>
                <span className="block text-sm text-white/60">{text}</span>
              </span>
            </li>
          ))}
        </ul>
      </aside>
    </main>
  );
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5 font-heading text-[15px] font-extrabold tracking-tight">
      <span className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground">
        <svg viewBox="0 0 24 24" className="size-4" aria-hidden="true">
          <path d="M5 12v0M8.5 9v6M12 6v12M15.5 9v6M19 11v2" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        </svg>
      </span>
      Voice Agents
    </div>
  );
}

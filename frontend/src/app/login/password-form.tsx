"use client";

import Link from "next/link";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api/client";

import { Brand } from "@/components/shell/brand";
import { VoiceOrb } from "@/components/voice-orb";

export default function LoginPage({ signup, google, message, minutes }: { minutes: number; signup: boolean; google: boolean; message: string }) {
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
    }).catch(() => null);
    if (!res) {
      setError("Couldn’t reach the sign-in service. Check your connection and try again.");
      setPending(false);
      return;
    }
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
    <main className="grid min-h-dvh bg-card lg:grid-cols-2 lg:p-4">
      <div className="flex flex-col px-6 py-8 sm:px-12">
        <Link className="inline-flex self-start" href="/"><Brand /></Link>
        <div className="flex flex-1 items-center">
          <div className="mx-auto w-full max-w-sm py-12">
            <h1 className="font-heading text-4xl font-semibold tracking-tight">Sign in</h1>
            <p className="mt-2 text-sm text-muted-foreground">{signup ? "Start a free trial with Google, or sign in to your workspace." : "Sign in to your workspace."}</p>
            {google && (
              <a href="/api/auth/google/start" className="mt-6 block rounded-xl border border-input p-3 text-center text-sm font-semibold hover:bg-muted">Continue with Google</a>
            )}
            {google && <div className="mt-6 flex items-center gap-3 text-xs text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">or use email</div>}
            {message && <p role="alert" className="mt-3">{message}</p>}
            <form onSubmit={onSubmit} className="mt-6 space-y-5">
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input id="email" name="email" placeholder="you@company.com" type="email" autoComplete="email" required autoFocus className="h-11" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="password">Password</Label>
                <div className="relative">
                  <Input
                    id="password"
                    name="password"
                    placeholder="Enter your password"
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
        <p className="text-xs text-muted-foreground">{signup ? `Sign up with Google for a ${minutes}-minute trial.` : "Ask your organization owner for access."} <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link></p>
      </div>

      <aside className="soft-grid relative hidden flex-col items-center justify-center overflow-hidden rounded-3xl bg-background p-10 text-center lg:flex">
        <div className="voice-stage w-full max-w-[min(54vh,520px)] rounded-full"><VoiceOrb /></div>
        <h2 className="max-w-md text-4xl font-semibold tracking-tight">From first greeting to follow-up.</h2>
        <p className="mt-4 max-w-sm text-base leading-relaxed text-muted-foreground">Try a booking or support call, then see what the agent captured.</p>
        <Link href="/demo" className="mt-6 rounded-full border border-input bg-card px-5 py-3 text-sm font-semibold hover:bg-accent">Explore the demo →</Link>
      </aside>
    </main>
  );
}

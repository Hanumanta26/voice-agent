import Link from "next/link";
import { cookies } from "next/headers";
import { Suspense } from "react";
import WorkspaceHome from "./workspace-home";
import { publicOptions } from "@/lib/server/public-options";

async function Home() {
  if ((await cookies()).has("vap_refresh")) return <WorkspaceHome />;
  const options = await publicOptions();
  const signup = options.signup && !!options.google_client_id;
  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col justify-center gap-7 px-6">
      <p className="font-semibold text-primary">Voice Agents</p>
      <h1 className="max-w-3xl text-5xl font-bold tracking-tight sm:text-7xl">
        Build a voice agent you can talk to.
      </h1>
      <p className="max-w-xl text-lg text-muted-foreground">
        Choose a template, shape the conversation and test your agent in English, Hindi or Hinglish. Review
        the transcript and see how quickly it replies.
      </p>
      <div className="flex flex-wrap gap-3">
        <Link className="rounded-lg bg-primary px-5 py-3 text-primary-foreground" href="/demo">
          Explore the platform
        </Link>
        {signup && (
          <a className="rounded-lg border px-5 py-3" href="/api/auth/google/start">
            Sign up free with Google, {options.trial_minutes} minutes included
          </a>
        )}
      </div>
      <div className="flex gap-5 text-sm">
        <Link href="/login">Password sign-in</Link>
        <Link href="/privacy">Privacy</Link>
        <Link href="/terms">Terms</Link>
      </div>
    </main>
  );
}
export default function Page() {
  return (
    <Suspense fallback={<main className="p-8">Loading workspace…</main>}>
      <Home />
    </Suspense>
  );
}

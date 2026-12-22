import { ArrowRight, ArrowUpRight, AudioLines } from "lucide-react";
import Link from "next/link";
import { cookies } from "next/headers";
import { Suspense } from "react";
import { Brand } from "@/components/shell/brand";
import { publicOptions } from "@/lib/server/public-options";
import WorkspaceHome from "./workspace-home";
import { VoicePreview } from "./voice-preview";
import { Scenarios } from "./scenarios";

function SoundField() {
  return (
    <svg viewBox="0 0 1500 400" preserveAspectRatio="none" fill="none" aria-hidden="true"
      className="pointer-events-none absolute inset-x-0 bottom-0 h-[300px] w-full sm:h-[400px]">
      <defs>
        <linearGradient id="sound-field">
          <stop stopColor="#00ae85" />
          <stop offset=".22" stopColor="#2bb78c" />
          <stop offset=".5" stopColor="#90dd98" />
          <stop offset=".76" stopColor="#0eae8d" />
          <stop offset="1" stopColor="#1cbdc6" />
        </linearGradient>
      </defs>
      <g stroke="url(#sound-field)" strokeWidth="1.2">
        {Array.from({ length: 72 }, (_, i) => (
          <path key={i} opacity={.19 + i / 330}
            d={`M-10 ${138 + i * 2.5} C205 ${-100 + i * 6.6} 268 ${499 - i * 6.4} 550 ${284 - i * 1.25} S820 ${226 + i * 1.7} 1010 ${244 - i * .8} C1260 ${50 + i * 5.7} 1285 ${510 - i * 7.3} 1510 ${90 + i * 3.4}`} />
        ))}
      </g>
    </svg>
  );
}

async function Home() {
  if ((await cookies()).has("vap_refresh")) return <WorkspaceHome />;
  const options = await publicOptions();
  const signup = options.signup && !!options.google_client_id;
  return (
    <div className="min-h-dvh">
      <header className="border-b border-border/70 bg-card">
        <div className="mx-auto flex h-[72px] max-w-7xl items-center justify-between px-5 sm:px-10">
          <Link href="/" className="flex"><Brand /></Link>
          <nav aria-label="Main" className="hidden items-center gap-9 text-sm font-medium text-muted-foreground md:flex">
            <a href="#voices" className="hover:text-primary">Voice samples</a>
            <a href="#use-cases" className="hover:text-primary">Use cases</a>
            <Link href="/demo" className="hover:text-primary">Interactive demo</Link>
          </nav>
          <div className="flex items-center gap-5 text-sm font-medium">
            <Link href="/login" className="hover:text-primary">Sign in</Link>
            {signup && <a href="/api/auth/google/start" className="hidden items-center gap-2 rounded-lg bg-foreground px-4 py-2.5 text-card hover:opacity-90 sm:inline-flex">Get started <ArrowUpRight size={16} /></a>}
          </div>
        </div>
      </header>
      <main>
        <div className="sound-stage relative isolate overflow-hidden border-b">
          <SoundField />
          <div className="relative mx-auto max-w-6xl px-4 pt-12 pb-12 text-center md:pt-16 md:pb-20">
            <p className="mb-5 inline-flex items-center gap-2 text-sm font-medium text-primary">
              <AudioLines size={18} /> English, Hindi &amp; Hinglish
            </p>
            <h1 className="font-heading font-semibold">AI voice agents for<br /><span className="text-primary">customer calls.</span></h1>
            <p className="mx-auto mt-5 max-w-[570px] text-balance leading-relaxed text-muted-foreground sm:text-lg">
              Automate appointment booking, sales follow-ups and customer support. Test every voice in your browser.
            </p>
            <div className="mt-7 mb-12 flex flex-wrap items-center justify-center gap-3 sm:mb-14">
              <Link href="/demo" className="inline-flex h-12 items-center gap-3 rounded-xl bg-primary px-5 text-sm font-semibold text-primary-foreground hover:brightness-110">
                Explore the platform <ArrowRight size={17} />
              </Link>
              {signup && <a href="/api/auth/google/start" className="inline-flex h-12 items-center rounded-xl border border-input bg-card px-5 text-sm font-semibold hover:bg-accent"><span className="sm:hidden">Free trial</span><span className="hidden sm:inline">Try {options.trial_minutes} minutes free</span></a>}
            </div>
            <VoicePreview />
          </div>
        </div>
        <Scenarios />
      </main>
      <footer className="mx-auto flex max-w-6xl gap-6 border-t px-5 py-6 text-sm text-muted-foreground sm:px-10">
        <Link href="/login" className="mr-auto hover:text-primary">Password sign-in</Link>
        <Link href="/privacy">Privacy</Link><Link href="/terms">Terms</Link>
      </footer>
    </div>
  );
}

export default function Page() {
  return <Suspense fallback={<main role="status" className="grid min-h-dvh place-items-center"><Brand /></main>}><Home /></Suspense>;
}

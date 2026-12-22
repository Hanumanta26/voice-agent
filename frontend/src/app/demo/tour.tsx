"use client";
import { AudioLines, Bot, ArrowUpRight } from "lucide-react";
import { Brand } from "@/components/shell/brand";
import { CallTrend } from "@/components/charts/call-trend";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { HBar } from "@/components/charts/stats";
import { Segmented } from "@/components/ui/segmented";
import { useState } from "react";
import Link from "next/link";
import { Button, buttonVariants } from "@/components/ui/button";
import { selectClass } from "@/components/ui/fields";
import { LANGUAGES, type Schemas } from "@/lib/api/client";
import { DemoCall } from "./demo-call";

type Options = Schemas["PublicOptions"];
type Catalog = { templates: Schemas["AgentTemplate"][]; voices: Schemas["Voice"][] };
type Tab = "dashboard" | "agents" | "playground";

// Fixed sample data. The tour never calls customer APIs.
const WEEK = [[9, 7], [17, 14], [13, 10], [25, 21], [19, 16], [28, 23], [17, 13]].map(([calls, connected], index) => ({
  day: "2026-12-" + String(index + 6).padStart(2, "0"), calls, connected,
}));
// The same sample values trial calls use, so the greetings read naturally.
const SAMPLE: Record<string, string> = {
  name: "Alex",
  company: "Sample Studio",
  amount: "500 rupees",
  due_date: "Monday",
  role: "support specialist",
};
const fill = (text: string) => text.replace(/\{(\w+)\}/g, (all, key: string) => SAMPLE[key] ?? all);
const CALLS = [
  ["Riya S.", "Sales qualifier", "Interested, call back Friday", "2:41"],
  ["Arjun M.", "Appointment booking", "Booked 12 Dec, 11:00", "1:58"],
  ["Neha K.", "Payment reminder", "Will pay on 15 Dec", "1:12"],
  ["Vikram P.", "Feedback survey", "Rated 4 / 5", "0:54"],
  ["Sana A.", "Candidate screening", "Shortlisted", "3:20"],
];

function SignUp({ options, signedIn, children }: { options: Options; signedIn: boolean; children?: string }) {
  if (signedIn)
    return (
      <Link href="/" className={buttonVariants({ size: "lg" })}>
        Open your workspace
      </Link>
    );
  if (options.signup && options.google_client_id)
    return (
      <a href="/api/auth/google/start" className={buttonVariants({ size: "lg" })}>
        {children || `Try ${options.trial_minutes} minutes free`}
      </a>
    );
  return (
    <span className="text-sm text-muted-foreground">
      Have an account? <Link href="/login" className="text-primary">Sign in</Link>
    </span>
  );
}

const excerpts = [
  ["What would you like to see in the demo?", "Could we talk about pricing on Friday?"],
  ["Can I confirm the 12th at eleven?", "Yes, please book that slot."],
  ["When will you be able to pay?", "I can make the payment on the 15th."],
  ["How would you rate your visit out of five?", "Four. The service was very good."],
  ["Do you have experience with customer support?", "Yes, I have two years on a support team."],
];

const demoTemplates = ["sales_qualifier", "appointment_booking", "payment_reminder", "feedback_survey", "candidate_screening"];

function Dashboard({ onTry }: { onTry: (id: string) => void }) {
  const [row, setRow] = useState<number | null>(null);
  return (
    <div className="space-y-6">
      <section className="grid gap-5 lg:grid-cols-[minmax(0,1.8fr)_minmax(300px,1fr)]">
        <CallTrend demo data={WEEK} days={7} since={WEEK[0].day} totals={{calls:128,connected:104}} />
        <div className="surface flex flex-col gap-4 p-5">
          <h2 className="text-lg font-semibold">Calls by agent</h2>
          {CALLS.map(([, agent], i) => <HBar key={agent} label={agent} value={[46,32,25,16,9][i]} max={46} />)}
          <div className="mt-auto flex items-center justify-between gap-4 border-t pt-4 text-xs text-muted-foreground">
            <span>Average reply <strong className="block text-lg text-foreground">840 ms</strong></span>
            <span>Minutes used <strong className="block text-lg text-foreground">312</strong></span>
          </div>
        </div>
      </section>
      <Dialog open={row !== null} onOpenChange={open => { if (!open) setRow(null); }}>
        <DialogContent className="sm:max-w-lg">
          {row !== null && <>
            <DialogHeader>
              <DialogTitle>{CALLS[row][1]}</DialogTitle>
              <DialogDescription>Sample call with {CALLS[row][0]} · {CALLS[row][3]}</DialogDescription>
            </DialogHeader>
            <div className="rounded-lg bg-muted p-4"><p className="eyebrow text-muted-foreground">Outcome</p><p className="mt-1 font-semibold">{CALLS[row][2]}</p></div>
            <h3 className="font-semibold">Transcript excerpt</h3>
            {excerpts[row].map((text,i) => <p key={text}><strong className="mr-2">{i ? "Caller" : "Agent"}</strong>{text}</p>)}
            <Button onClick={() => onTry(demoTemplates[row])}>Open playground <ArrowUpRight /></Button>
          </>}
        </DialogContent>
      </Dialog>
      <section className="surface overflow-hidden">
        <h2 className="px-5 py-4 text-lg font-semibold">Recent calls</h2>
        <table className="w-full text-left text-sm">
          <thead className="bg-muted/60 text-xs text-muted-foreground">
            <tr>
              {["Contact", "Agent", "Outcome", "Length"].map((h,i) => (
                <th key={h} className={i === 1 ? "hidden p-4 font-medium sm:table-cell" : "p-4 font-medium"}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {CALLS.map((row,index) => (
              <tr key={row[0]} className="border-t">
                {row.map((cell, i) => (
                  <td key={i} className={i === 1 ? "hidden p-4 sm:table-cell" : "p-3 sm:p-4"}>
                    {i === 0 ? <button className="inline-flex items-center gap-1 text-left font-semibold text-primary hover:underline" onClick={() => setRow(index)}>{cell} <ArrowUpRight size={14}/></button> : cell}
                    {i === 0 && <span className="mt-1 block text-xs text-muted-foreground sm:hidden">{row[1]}</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function Agents({ catalog, onTry }: { catalog: Catalog; onTry: (id: string) => void }) {
  if (!catalog.templates.length) return <p>Agent templates are unavailable right now.</p>;
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {catalog.templates.map((t) => (
        <article key={t.id} className="surface flex flex-col gap-3 p-5">
          <h3 className="flex items-center gap-2 text-lg font-semibold"><Bot size={20} className="text-primary" /> {t.name}</h3>
          <p className="text-sm text-muted-foreground">{t.description}</p>
          {t.config.first_message && (
            <blockquote className="border-l-2 pl-3 text-sm italic">“{fill(t.config.first_message)}”</blockquote>
          )}
          <Button variant="outline" className="mt-auto self-start" onClick={() => onTry(t.id)}>
            Try in the playground
          </Button>
        </article>
      ))}
    </div>
  );
}

function Playground({
  catalog,
  options,
  signedIn,
  agent,
  setAgent,
}: {
  catalog: Catalog;
  options: Options;
  signedIn: boolean;
  agent: string;
  setAgent: (id: string) => void;
}) {
  const [language, setLanguage] = useState<NonNullable<Schemas["CallOverrides"]["language"]>>("en-IN");
  const [voice, setVoice] = useState("");
  const [asked, setAsked] = useState(false);
  const available = catalog.voices.filter((v) => v.languages.includes(language));
  const current = available.find((v) => v.id === voice) || available[0];
  const template = catalog.templates.find((t) => t.id === agent) || catalog.templates[0];
  const sample = current?.samples?.[language];
  return (
    <div className="grid gap-6 md:grid-cols-[minmax(220px,1fr)_minmax(0,2fr)]">
      <section className="surface space-y-4 p-5">
        <label className="block">
          Agent
          <select disabled={!catalog.templates.length} className={selectClass} value={template?.id ?? ""} onChange={(e) => setAgent(e.target.value)}>
            {!catalog.templates.length && <option value="">Templates unavailable</option>}
            {catalog.templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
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
          <select disabled={!available.length} className={selectClass} value={current?.id ?? ""} onChange={(e) => setVoice(e.target.value)}>
            {!available.length && <option value="">No voices available</option>}
            {available.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
        {sample ? (
          <audio controls src={sample} className="w-full" />
        ) : (
          <p className="text-sm text-muted-foreground">No recorded sample for this language.</p>
        )}
      </section>
      <section className="surface space-y-4 p-5">
        <h3 className="text-lg font-semibold">{template?.name ?? "Agent"}</h3>
        {template && <p className="text-sm text-muted-foreground">{template.description}</p>}
        {template?.config.first_message && (
          <blockquote className="border-l-2 pl-3 text-sm italic">“{fill(template.config.first_message)}”</blockquote>
        )}
        {asked ? (
          <div className="space-y-3 rounded-lg bg-muted p-4">
            <p className="font-semibold">{signedIn ? "Test a call in your workspace" : "Talk to this agent with a free account"}</p>
            <p className="text-sm">
              {options.signup && options.google_client_id && !signedIn && `Sign up with Google to get ${options.trial_minutes} free minutes. `}Open the playground in your workspace to edit the agent, change voices and review transcripts.
            </p>
            <SignUp options={options} signedIn={signedIn} />
          </div>
        ) : (
          <Button size="lg" onClick={() => setAsked(true)}>
            <AudioLines /> Start call
          </Button>
        )}
        {options.demo && options.site_key && (
          <details className="rounded-lg border p-4">
            <summary className="cursor-pointer">Or try a one-minute demo call without an account</summary>
            <div className="mt-3">
              <DemoCall options={options} />
            </div>
          </details>
        )}
      </section>
    </div>
  );
}

export function Tour({ options, catalog, signedIn }: { options: Options; catalog: Catalog; signedIn: boolean }) {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [agent, setAgent] = useState(catalog.templates[0]?.id ?? "");
  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 pb-12 sm:px-8">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b py-5">
        <Link href="/" className="inline-flex"><Brand /></Link>
        <SignUp options={options} signedIn={signedIn} />
      </header>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow mb-2 text-primary">Sample workspace</p>
          <h1 className="text-3xl font-semibold">Explore the platform</h1>
          <p className="mt-1 text-sm text-muted-foreground">Explore sample calls, choose an agent and try different voices.</p>
        </div>
        <Segmented<Tab> label="Demo sections" value={tab} onChange={setTab} options={[
          {value:"dashboard", label:"Dashboard"}, {value:"agents", label:"Agents"}, {value:"playground", label:"Playground"},
        ]} />
      </div>
      {tab === "dashboard" && <Dashboard onTry={id => { setAgent(id); setTab("playground"); }} />}
      {tab === "agents" && (
        <Agents
          catalog={catalog}
          onTry={(id) => {
            setAgent(id);
            setTab("playground");
          }}
        />
      )}
      {tab === "playground" && (
        <Playground catalog={catalog} options={options} signedIn={signedIn} agent={agent} setAgent={setAgent} />
      )}
    </main>
  );
}

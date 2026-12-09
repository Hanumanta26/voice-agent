"use client";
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
const STATS = [
  ["Calls this week", "128"],
  ["Connected", "104"],
  ["Average reply", "840 ms"],
  ["Minutes used", "312"],
];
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
        {children || `Sign up free with Google, ${options.trial_minutes} minutes included`}
      </a>
    );
  return (
    <span className="text-sm text-muted-foreground">
      Sign-up opens soon. Have an account? <Link href="/login" className="text-primary">Sign in</Link>
    </span>
  );
}

function Dashboard() {
  return (
    <div className="space-y-6">
      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {STATS.map(([label, value]) => (
          <div className="rounded-xl border p-4" key={label}>
            <p className="text-sm text-muted-foreground">{label}</p>
            <strong className="text-2xl">{value}</strong>
          </div>
        ))}
      </section>
      <section className="overflow-x-auto rounded-xl border">
        <table className="w-full text-left text-sm">
          <thead className="text-muted-foreground">
            <tr>
              {["Contact", "Agent", "Outcome", "Length"].map((h) => (
                <th key={h} className="p-3 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {CALLS.map((row) => (
              <tr key={row[0]} className="border-t">
                {row.map((cell, i) => (
                  <td key={i} className="p-3">
                    {cell}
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
        <article key={t.id} className="flex flex-col gap-3 rounded-xl border p-5">
          <h3 className="text-lg font-semibold">{t.name}</h3>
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
    <div className="grid gap-6 md:grid-cols-[minmax(220px,1fr)_2fr]">
      <section className="space-y-4 rounded-xl border p-5">
        <label className="block">
          Agent
          <select className={selectClass} value={template?.id ?? ""} onChange={(e) => setAgent(e.target.value)}>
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
          <select className={selectClass} value={current?.id ?? ""} onChange={(e) => setVoice(e.target.value)}>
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
      <section className="space-y-4 rounded-xl border p-5">
        <h3 className="text-lg font-semibold">{template?.name ?? "Agent"}</h3>
        {template && <p className="text-sm text-muted-foreground">{template.description}</p>}
        {template?.config.first_message && (
          <blockquote className="border-l-2 pl-3 text-sm italic">“{fill(template.config.first_message)}”</blockquote>
        )}
        {asked ? (
          <div className="space-y-3 rounded-lg bg-muted p-4">
            <p className="font-semibold">Talk to this agent with a free account</p>
            <p className="text-sm">
              Sign up with Google to get {options.trial_minutes} free minutes. You can edit the agent, pick any voice
              and see reply times and the transcript after each call.
            </p>
            <SignUp options={options} signedIn={signedIn} />
          </div>
        ) : (
          <Button size="lg" onClick={() => setAsked(true)}>
            Start call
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
  const tabs: [Tab, string][] = [
    ["dashboard", "Dashboard"],
    ["agents", "Agents"],
    ["playground", "Playground"],
  ];
  return (
    <main className="mx-auto max-w-6xl space-y-6 p-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link href="/" className="font-semibold text-primary">
            Voice Agents
          </Link>
          <h1 className="text-3xl font-bold">Explore the platform</h1>
          <p className="text-sm text-muted-foreground">
            Sample workspace. Look around freely; sign up when you want to make a call.
          </p>
        </div>
        <SignUp options={options} signedIn={signedIn} />
      </header>
      <nav className="flex gap-2 border-b" role="tablist">
        {tabs.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === key ? "border-primary text-foreground" : "border-transparent text-muted-foreground"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>
      {tab === "dashboard" && <Dashboard />}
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

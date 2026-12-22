"use client";

import { CalendarDays, Headphones, PhoneOutgoing, CheckCircle2, ArrowRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Segmented } from "@/components/ui/segmented";

const examples = [
  { name: "Appointments", icon: CalendarDays, title: "Book the right time", copy: "Offer a time, confirm the caller’s choice and capture the details your team needs.",
    lines: ["Could I move my visit to Thursday?", "We have 11 AM or 3 PM. Which works for you?", "Three would be perfect."],
    result: "Reschedule requested", detail: "Thursday, 3 PM" },
  { name: "Sales", icon: PhoneOutgoing, title: "Qualify a new lead", copy: "Ask about the customer’s needs and agree on a follow-up while they’re still on the line.",
    lines: ["We need a plan for our whole office.", "How many people will need access?", "Around 45. Can we talk tomorrow?"],
    result: "Follow-up requested", detail: "45 seats · Tomorrow" },
  { name: "Support", icon: Headphones, title: "Answer routine questions", copy: "Use your knowledge base to give specific answers and flag issues that need a person.",
    lines: ["Do you accept returns in store?", "Yes. Please bring the receipt within 14 days of purchase.", "Great, I’ll come by today."],
    result: "Question answered", detail: "In-store returns" },
];

export function Scenarios() {
  const [selected, setSelected] = useState(0);
  const item = examples[selected];
  return (
    <section id="use-cases" className="mx-auto grid max-w-6xl scroll-mt-10 items-center gap-9 px-5 py-14 sm:px-10 lg:grid-cols-2 lg:gap-20 lg:py-20">
      <div>
        <p className="eyebrow mb-4 text-primary">Use cases</p>
        <Segmented label="Example calls" value={selected} onChange={setSelected} className="flex-wrap bg-card"
          options={examples.map(({name, icon: Icon},i) => ({value:i,label:<><Icon className="hidden size-4 sm:block"/>{name}</>}))} />
        <h2 className="mt-6 text-3xl font-semibold sm:text-4xl">{item.title}</h2>
        <p className="mt-3 max-w-md leading-relaxed text-muted-foreground">{item.copy}</p>
        <Link href="/demo" className="mt-6 inline-flex items-center gap-2 font-semibold text-primary hover:underline">See the workspace <ArrowRight size={16} /></Link>
      </div>
      <article className="surface overflow-hidden" aria-live="polite">
        <div className="flex items-center justify-between border-b px-5 py-4 text-sm font-semibold">
          <span className="flex items-center gap-2"><item.icon size={17} className="text-primary" /> {item.name}</span>
          <span className="text-xs font-normal text-muted-foreground">Sample conversation</span>
        </div>
        <div className="space-y-4 p-5 text-sm">
          {item.lines.map((line,i) => <div key={line} className="flex items-start gap-3">
            <span className={i === 1 ? "w-12 shrink-0 font-semibold text-primary" : "w-12 shrink-0 text-muted-foreground"}>{i === 1 ? "Agent" : "Caller"}</span>
            <span>{line}</span></div>)}
        </div>
        <div className="flex flex-wrap items-center gap-2 bg-accent/65 px-5 py-4 text-sm text-accent-foreground">
          <CheckCircle2 size={16}/><strong>{item.result}</strong><span className="sm:ml-auto">{item.detail}</span>
        </div>
      </article>
    </section>
  );
}

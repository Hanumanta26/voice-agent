"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";
import { percent } from "@/lib/format";
import { cn } from "@/lib/utils";

type Day = { day: string; calls: number; connected: number };
type Series = "calls" | "connected" | "rate";
const DAY = 86_400_000;
const dateLabel = (day: string) => new Date(day).toLocaleDateString("en-GB", { day:"numeric", month:"short", timeZone:"UTC" });

export function CallTrend({ data, totals, since, days, history, demo = false, comparison }: {
  data: Day[];
  totals: { calls: number; connected: number };
  since: string;
  days: number;
  history?: string;
  demo?: boolean;
  comparison?: string;
}) {
  const gradient = useId();
  const [series, setSeries] = useState<Series>("calls");
  const [selected, setSelected] = useState<string>();
  const [hover, setHover] = useState<string>();
  const start = Date.parse(since.slice(0, 10));
  const byDate = new Map(data.map(d => [d.day, d]));
  const columns = Array.from({ length: days }, (_, i) => {
    const day = new Date(start + i * DAY).toISOString().slice(0,10);
    return byDate.get(day) ?? { day, calls: 0, connected: 0 };
  });
  const index = columns.findIndex(c => c.day === (selected ?? hover));
  const active = index < 0 ? columns.length - 1 : index;
  const point = columns[active];
  const max = series === "rate" ? 100 : Math.max(4, Math.ceil(Math.max(...columns.map(c => c[series])) / 4) * 4);
  const x = (i: number) => i * 100 / (days - 1);
  const values = columns.map(c => series === "rate" ? (c.calls ? 100 * c.connected / c.calls : null) : c[series]);
  const y = (v: number) => 100 - 100 * v / max;
  const caption = dateLabel(point.day) + " · " + point.calls + " calls · " + point.connected + " connected";
  const figures: { id: Series; label: string; value: string | number; hint?: string }[] = [
    {id: "calls", label: demo ? "Calls this week" : "Phone calls", value: totals.calls, hint: comparison},
    {id: "connected", label: "Connected", value: totals.connected},
    {id: "rate", label: "Connect rate", value: totals.calls ? percent(totals.connected / totals.calls) : "—"},
  ];
  return (
    <section className="surface overflow-hidden" aria-label="Phone performance">
      <div className="grid grid-cols-3 divide-x border-b bg-muted/35" role="group" aria-label="Chart metric">
        {figures.map(({id,label,value,hint}) => (
          <button type="button" key={id} onClick={() => setSeries(id)} aria-pressed={series === id}
            className={cn("flex flex-col gap-1 p-3 text-left focus-visible:-outline-offset-2 sm:px-5 sm:py-4",
              series === id ? "bg-card shadow-[inset_0_-2px_var(--primary)]" : "hover:bg-muted")}>
            <span className="text-xs font-medium text-muted-foreground sm:text-sm">{label}</span>
            <span className="flex flex-wrap items-baseline gap-2 text-xl font-semibold tracking-tight tabular-nums sm:text-3xl">{value}
              {hint && <span className="hidden text-xs font-medium tracking-normal text-muted-foreground xl:inline">{hint}</span>}
            </span>
          </button>
        ))}
      </div>
      <div className="px-4 pt-4 pb-3 sm:px-5">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground tabular-nums">{caption}</span>
          <span>{series === "rate" ? point.calls ? percent(point.connected / point.calls) : "No calls" : "Daily volume"} · UTC</span>
        </div>
        <div className="relative mr-2 ml-10 h-44">
          {[0, 1, 2, 3, 4].map(i => (
            <div key={i} className="absolute inset-x-0 border-t border-dashed" style={{top: i * 25 + "%"}}>
              <span className="absolute right-full mr-2 -translate-y-1/2 text-[11px] text-muted-foreground">{max * (4 - i) / 4}{series === "rate" && "%"}</span>
            </div>
          ))}
          <svg aria-hidden viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible text-primary">
            <defs><linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".18"/><stop offset="1" stopColor="currentColor" stopOpacity=".015"/>
            </linearGradient></defs>
            {series !== "rate" && <polygon points={`0,100 ${values.map((v,i) => x(i) + "," + y(v ?? 0)).join(" ")} 100,100`} fill={`url(#${gradient})`} />}
            <path d={values.map((v,i) => v === null ? "" : (values[i-1] == null ? "M" : "L") + x(i) + " " + y(v)).join(" ")}
              vectorEffect="non-scaling-stroke" stroke="currentColor" strokeWidth="2.3" strokeLinejoin="round" fill="none"/>
          </svg>
          {values.map((v,i) => v !== null && (active === i || days <= 8 || (values[i-1] == null && values[i+1] == null)) && (
            <span key={i} className={cn("absolute size-1.5 -translate-1/2 rounded-full bg-primary", active === i && "size-2.5 ring-2 ring-card")}
              style={{left:x(i)+"%", top:y(v)+"%"}} />
          ))}
          <div className="absolute inset-y-0 border-l border-dashed border-primary/50" style={{left:x(active)+"%"}} />
          <input type="range" min="0" max={days - 1} value={active} aria-label="Inspect calls by day" aria-valuetext={caption}
            className="absolute inset-0 h-full w-full cursor-crosshair opacity-0"
            onPointerMove={e => {
              if (e.pointerType !== "mouse") return;
              const rect = e.currentTarget.getBoundingClientRect();
              const i = Math.round((e.clientX - rect.left) * (days - 1) / rect.width);
              if (columns[i]) setHover(columns[i].day);
            }}
            onClick={e => setSelected(columns[e.currentTarget.valueAsNumber].day)}
            onChange={e => setSelected(columns[e.target.valueAsNumber].day)} />
        </div>
        <div className="mt-3 ml-7 flex justify-between text-[11px] text-muted-foreground">
          {[0,1,2,3].map(i => <span key={i}>{dateLabel(columns[Math.round((days - 1) * i / 3)].day)}</span>)}
        </div>
        {history && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs">
          {selected ? <button type="button" onClick={() => {setSelected(undefined); setHover(undefined);}} className="text-primary hover:underline">Clear selected day</button>
            : <span className="text-muted-foreground">First and last days are partial</span>}
          <Link className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
            prefetch={false} href={history + "&day=" + point.day + (active === 0 ? "&since=" + encodeURIComponent(since) : "")}>
            Review calls on {dateLabel(point.day)} <ArrowUpRight size={14} />
          </Link>
        </div>}
      </div>
    </section>
  );
}

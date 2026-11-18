"use client";

import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Schemas } from "@/lib/api/client";

export type AnalysisField = Schemas["AnalysisField"];

const selectClass = "h-9 rounded-md border bg-background px-2 text-sm";

export function toFieldName(label: string): string {
  return label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^(\d)/, "f_$1")
    .slice(0, 40);
}

/** Fields the LLM fills from each call's transcript, e.g. "budget" or "interested". */
export function AnalysisFieldsEditor({
  value,
  onChange,
}: {
  value: AnalysisField[];
  onChange: (fields: AnalysisField[]) => void;
}) {
  const update = (i: number, patch: Partial<AnalysisField>) => onChange(value.map((f, j) => (j === i ? { ...f, ...patch } : f)));

  return (
    <div className="space-y-3">
      {value.length === 0 && <p className="text-sm text-muted-foreground">No fields. Every call still gets a summary and an outcome.</p>}
      {value.map((f, i) => (
        <div key={i} className="grid gap-2 rounded-md border p-3 sm:grid-cols-[10rem_minmax(0,1fr)_8rem_auto]">
          <Input
            aria-label="Field name"
            placeholder="budget"
            value={f.name}
            pattern="[a-z][a-z0-9_]{0,39}"
            title="lowercase letters, digits and _"
            required
            onChange={(e) => update(i, { name: toFieldName(e.target.value) })}
          />
          <Input
            aria-label="What to look for"
            placeholder="Monthly budget the person mentions"
            value={f.description}
            required
            maxLength={300}
            onChange={(e) => update(i, { description: e.target.value })}
          />
          <select
            aria-label="Type"
            className={selectClass}
            value={f.type}
            onChange={(e) => update(i, { type: e.target.value as AnalysisField["type"] })}
          >
            <option value="string">Text</option>
            <option value="number">Number</option>
            <option value="boolean">Yes / no</option>
            <option value="enum">One of…</option>
          </select>
          <Button type="button" size="icon" variant="ghost" aria-label="Remove field" onClick={() => onChange(value.filter((_, j) => j !== i))}>
            <Trash2 className="size-4" />
          </Button>
          {f.type === "enum" && (
            <Input
              className="sm:col-span-4"
              aria-label="Allowed values"
              placeholder="Allowed values, comma separated: hot, warm, cold"
              value={(f.options ?? []).join(", ")}
              onChange={(e) => update(i, { options: e.target.value.split(",").map((o) => o.trim()).filter(Boolean) })}
            />
          )}
        </div>
      ))}
      {value.length < 30 && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => onChange([...value, { name: "", description: "", type: "string", options: [] }])}
        >
          <Plus className="size-4" /> Add field
        </Button>
      )}
    </div>
  );
}

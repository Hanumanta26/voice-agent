"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";

/** Copies `text` and shows a tick for a moment. */
export function CopyButton({ text, label = "Copy", showLabel }: { text: string; label?: string; showLabel?: boolean }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      type="button"
      variant="outline"
      size={showLabel ? "sm" : "icon-sm"}
      aria-label={label}
      onClick={() =>
        navigator.clipboard.writeText(text).then(
          () => {
            setDone(true);
            setTimeout(() => setDone(false), 1500);
          },
          () => toast.error("Could not copy. Select the text and copy it yourself."),
        )
      }
    >
      {done ? <Check className="text-success" /> : <Copy />}
      {showLabel && (done ? "Copied" : label)}
    </Button>
  );
}

/** A dark code block with a copy button in its corner. */
export function CodeBlock({ code, label }: { code: string; label?: string }) {
  return (
    <div className="relative">
      <pre
        aria-label={label}
        className="overflow-x-auto rounded-lg bg-[#111418] p-4 pr-14 font-mono text-xs leading-relaxed text-[#e6e8eb]"
      >
        {code}
      </pre>
      <div className="absolute top-2 right-2 [&_button]:border-white/15 [&_button]:bg-white/5 [&_button]:text-white [&_button:hover]:bg-white/10">
        <CopyButton text={code} label="Copy code" />
      </div>
    </div>
  );
}

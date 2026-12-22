"use client";

import { ChevronLeft, ChevronRight, ExternalLink, X } from "lucide-react";
import Link from "next/link";
import { Dialog } from "@base-ui/react/dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { CallReview } from "./call-review";

export type ReviewQueue = { ids: string[]; index: number };

// Freeze the result order while reviewing. Incoming calls must not move the next button.
export function ReviewPanel({ queue, setQueue, orgId }: {
  queue: ReviewQueue | null;
  setQueue: (q: ReviewQueue | null) => void;
  orgId: string;
}) {
  const id = queue?.ids[queue.index];
  return (
    <Dialog.Root open={!!id} onOpenChange={open => { if (!open) setQueue(null); }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/25" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[760px] flex-col bg-background shadow-xl outline-none motion-safe:data-open:animate-in motion-safe:data-open:slide-in-from-right-10">
          <Dialog.Title className="sr-only">Review calls</Dialog.Title>
          {queue && id && <>
            <div className="flex shrink-0 items-center gap-1 border-b bg-card px-3 py-2 sm:px-5">
              <Button variant="ghost" size="icon" aria-label="Previous call" disabled={!queue.index}
                onClick={() => setQueue({...queue, index: queue.index - 1})}><ChevronLeft /></Button>
              <span role="status" className="text-sm font-medium tabular-nums">{queue.index+1} of {queue.ids.length}</span>
              <Button variant="ghost" size="icon" aria-label="Next call" disabled={queue.index >= queue.ids.length - 1}
                onClick={() => setQueue({...queue, index: queue.index + 1})}><ChevronRight /></Button>
              <Link href={`/orgs/${orgId}/calls/${id}`} aria-label="Open full call" className={buttonVariants({variant:"ghost",className:"ml-auto"})}>
                <ExternalLink /><span className="hidden sm:inline">Open full call</span>
              </Link>
              <Dialog.Close render={<Button size="icon" variant="ghost" aria-label="Close review" />}><X /></Dialog.Close>
            </div>
            <div key={id} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4 sm:p-6">
              <CallReview compact callId={id} />
            </div>
          </>}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

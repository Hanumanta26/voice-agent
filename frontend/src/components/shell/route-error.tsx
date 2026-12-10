"use client";

import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";

export type RouteErrorProps = { error: unknown; retry: () => void };

/**
 * What a page shows when it crashes while rendering, instead of a blank screen. Used by every error.tsx.
 * In development the message is shown to help debugging; in production Next replaces server error details
 * with a digest (an id to find in the server logs), which is shown instead.
 */
export function RouteError({ error, retry, fullScreen = false }: RouteErrorProps & { fullScreen?: boolean }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  const err = error instanceof Error ? (error as Error & { digest?: string }) : null;
  const detail = process.env.NODE_ENV === "development" ? err?.message : err?.digest && `Reference: ${err.digest}`;

  return (
    <div
      role="alert"
      className={
        fullScreen
          ? "flex min-h-dvh flex-col items-center justify-center gap-4 p-4 text-center"
          : "flex flex-col items-center justify-center gap-4 px-4 py-16 text-center"
      }
    >
      <span className="grid size-11 place-items-center rounded-full bg-destructive/10 text-destructive">
        <AlertTriangle className="size-5" />
      </span>
      <div>
        <h2 className="font-heading text-base font-bold">This page couldn&apos;t load</h2>
        <p className="mt-1 max-w-sm text-sm text-muted-foreground">
          Something went wrong on our side. Try again; if it keeps happening, reload the page.
        </p>
        {detail && <p className="mt-2 max-w-md font-mono text-xs break-words text-muted-foreground">{detail}</p>}
      </div>
      <div className="flex gap-2">
        <Button onClick={() => retry()}>Try again</Button>
        <Button variant="outline" nativeButton={false} render={<Link href="/" />}>
          Go to home
        </Button>
      </div>
    </div>
  );
}

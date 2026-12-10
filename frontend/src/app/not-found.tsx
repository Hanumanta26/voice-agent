import { SearchX } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 p-4 text-center">
      <span className="grid size-11 place-items-center rounded-full bg-primary/10 text-primary">
        <SearchX className="size-5" />
      </span>
      <div>
        <h1 className="font-heading text-base font-bold">Page not found</h1>
        <p className="mt-1 max-w-sm text-sm text-muted-foreground">The link may be old, or the page was moved.</p>
      </div>
      <Button nativeButton={false} render={<Link href="/" />}>
        Go to home
      </Button>
    </main>
  );
}

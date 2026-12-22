import { Suspense } from "react";
import { Brand } from "@/components/shell/brand";
import Link from "next/link";
import { googleMessage } from "@/lib/google-messages";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

async function LinkAccount({ searchParams }: { searchParams: Promise<{ reason?: string }> }) {
  const { reason } = await searchParams;
  return (
    <main className="mx-auto mt-12 max-w-md space-y-5 rounded-2xl border bg-card p-6 sm:mt-24 sm:p-8">
      <Link href="/"><Brand /></Link>
      <h1 className="text-3xl font-semibold">Link your Google account</h1>
      <p className="text-sm text-muted-foreground">Confirm the password for your existing workspace account.</p>
      <form method="post" action="/api/auth/google/link" className="space-y-4">
        <label>
          Password
          <Input name="password" type="password" autoComplete="current-password" required />
        </label>
        {reason && <p role="alert">{googleMessage(reason)}</p>}
        <Button size="lg" className="w-full" type="submit">Confirm and sign in</Button>
      </form>
      <Link className="block text-center text-sm text-primary" href="/login">Back to sign in</Link>
    </main>
  );
}

export default function Page(props: { searchParams: Promise<{ reason?: string }> }) {
  return (
    <Suspense fallback={<p>Loading…</p>}>
      <LinkAccount {...props} />
    </Suspense>
  );
}

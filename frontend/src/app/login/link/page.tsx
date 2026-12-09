import { Suspense } from "react";
import Link from "next/link";
import { googleMessage } from "@/lib/google-messages";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

async function LinkAccount({ searchParams }: { searchParams: Promise<{ reason?: string }> }) {
  const { reason } = await searchParams;
  return (
    <main className="mx-auto max-w-md space-y-5 px-6 py-24">
      <h1 className="text-3xl font-semibold">Link your Google account</h1>
      <p>Confirm the password for your existing workspace account.</p>
      <form method="post" action="/api/auth/google/link" className="space-y-4">
        <label>
          Password
          <Input name="password" type="password" autoComplete="current-password" required />
        </label>
        {reason && <p role="alert">{googleMessage(reason)}</p>}
        <Button type="submit">Confirm and sign in</Button>
      </form>
      <Link href="/login">Back to sign in</Link>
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

import { Brand } from "@/components/shell/brand";
import Link from "next/link";
export default function Terms() {
  return (
    <main className="mx-auto max-w-2xl space-y-6 px-5 py-12 leading-relaxed sm:px-8 sm:py-16 [&_p]:text-muted-foreground">
      <Link className="mb-6 inline-flex" href="/"><Brand /></Link>
      <h1 className="text-4xl font-bold">Terms of use</h1>
      <p>
        The playground and public demo are for evaluating AI voice agents. Use your own account and test data
        you have permission to share. Inform anyone participating that AI providers process speech and the
        platform saves a transcript.
      </p>
      <p>
        Demo and trial calls are subject to the time and availability limits shown in the app. Automated
        abuse, impersonation and attempts to bypass usage limits are prohibited. The platform administrator
        can suspend access for misuse.
      </p>
      <p>
        Review AI-generated replies and summaries before relying on them. Customer workspaces are also subject
        to their service agreement.
      </p>
    </main>
  );
}

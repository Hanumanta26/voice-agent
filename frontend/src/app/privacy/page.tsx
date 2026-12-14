import Link from "next/link";
export default function Privacy() {
  return (
    <main className="mx-auto max-w-2xl space-y-5 p-8 py-16">
      <Link href="/">Voice Agents</Link>
      <h1 className="text-4xl font-bold">Privacy</h1>
      <p>
        Google sign-in supplies your account identifier, verified email and profile name. We use them to
        identify your workspace. Session cookies keep you signed in. Sign-in events include the time, IP
        address and browser information.
      </p>
      <p>
        Browser calls send microphone audio to our voice service. Deepgram processes speech, Groq generates replies
        and Cartesia produces the agent voice (speech-to-speech agents use OpenAI for all three). We store transcripts, summaries and call performance in the
        workspace. Workspace members with call access can read these records.
      </p>
      <p>
        The demo uses Cloudflare Turnstile, your IP address and a visitor cookie to limit usage. Demo call
        content is scheduled for removal after one day. Use fictional details in test conversations.
      </p>
      <p>
        For help with a workspace record or deletion request, contact your workspace owner or the platform
        administrator.
      </p>
    </main>
  );
}

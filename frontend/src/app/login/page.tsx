import { Suspense } from "react";
import Login from "./password-form";
import { publicOptions } from "@/lib/server/public-options";
import { googleClient } from "@/lib/server/google";
import { googleMessage } from "@/lib/google-messages";

type Props = { searchParams: Promise<{ reason?: string }> };
async function Content({ searchParams }: Props) {
  const [options, google, query] = await Promise.all([publicOptions(), googleClient(), searchParams]);
  return <Login minutes={options.trial_minutes} signup={options.signup && !!google} google={!!google} message={googleMessage(query.reason)} />;
}
export default function Page(props: Props) {
  return (
    <Suspense fallback={<p className="p-8">Loading sign-in…</p>}>
      <Content {...props} />
    </Suspense>
  );
}

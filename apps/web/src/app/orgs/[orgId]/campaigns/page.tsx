import { ComingSoon } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <ComingSoon
      title="Campaigns"
      phase="Phase 3"
      items={["CSV upload with variables", "Calling-hours window, retries, DND list", "Concurrency limit, pause and resume, live progress"]}
    />
  );
}

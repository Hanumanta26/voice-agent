import { ComingSoon } from "@/components/shell/app-shell";

export default function Page() {
  return (
    <ComingSoon
      title="Knowledge"
      phase="Phase 4"
      items={["Upload PDFs and FAQs for RAG", "Webhook tools, transfer to a human, read-only DB lookup"]}
    />
  );
}

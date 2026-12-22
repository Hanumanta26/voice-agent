"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { CallReview } from "@/components/calls/call-review";
import { useOrgId } from "@/lib/hooks";

export default function CallPage() {
  const orgId = useOrgId()!;
  const { callId } = useParams<{callId:string}>();
  return (
    <div className="mx-auto max-w-4xl">
      <Link href={`/orgs/${orgId}/calls`} className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft size={16} /> All calls
      </Link>
      <CallReview key={callId} callId={callId} />
    </div>
  );
}

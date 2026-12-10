"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  AudioLines,
  BellRing,
  CalendarCheck,
  Headset,
  Loader2,
  Sparkles,
  TrendingUp,
  UserSearch,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { MeLoadError } from "@/components/shell/me-load-error";
import { Segmented } from "@/components/ui/segmented";
import { api, errorMessage, type Schemas } from "@/lib/api/client";
import { logout, useMe } from "@/lib/hooks";
import { qk } from "@/lib/queries/keys";
import { cn } from "@/lib/utils";

type Form = Schemas["OnboardingIn"];

const USE_CASES: { value: Form["use_case"]; label: string; hint: string; icon: LucideIcon }[] = [
  { value: "sales", label: "Sales", hint: "Call leads and qualify them", icon: TrendingUp },
  { value: "support", label: "Customer support", hint: "Answer incoming calls", icon: Headset },
  { value: "booking", label: "Appointments", hint: "Book and confirm visits", icon: CalendarCheck },
  { value: "reminders", label: "Reminders and collections", hint: "Payment and renewal reminders", icon: BellRing },
  { value: "screening", label: "Hiring", hint: "Screen job applicants", icon: UserSearch },
  { value: "other", label: "Something else", hint: "Start from a general assistant", icon: Sparkles },
];

const LANGUAGES: { value: Form["language"]; label: string }[] = [
  { value: "multi", label: "Hinglish" },
  { value: "hi", label: "Hindi" },
  { value: "en-IN", label: "English (India)" },
  { value: "en-US", label: "English (US)" },
];

const SIZES: NonNullable<Form["company_size"]>[] = ["1-10", "11-50", "51-200", "201-1000", "1000+"];

/**
 * The one-time form after a self-serve Google sign-up. Its answers name the workspace and shape the starter agent,
 * so the owner lands in the playground talking to an agent that already knows their business.
 */
export default function Onboarding() {
  const { orgId } = useParams<{ orgId: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { data: me, error: meError, refetch: refetchMe, isFetching: meFetching } = useMe();
  const membership = me?.memberships.find((m) => m.org.id === orgId);
  const [useCase, setUseCase] = useState<Form["use_case"] | "">("");
  const [language, setLanguage] = useState<Form["language"]>("multi");
  const [size, setSize] = useState<Form["company_size"]>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Nothing to fill in: already set up, or not this user's workspace to set up.
  const done = !!membership && !membership.org.needs_onboarding;
  useEffect(() => {
    if (done && !saving) router.replace(`/orgs/${orgId}`);
  }, [done, saving, orgId, router]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!useCase) {
      setError("Choose what you will use the agent for.");
      return;
    }
    const f = new FormData(event.currentTarget);
    setSaving(true);
    setError(null);
    const { data, error: failed } = await api.POST("/v1/orgs/{org_id}/onboarding", {
      params: { path: { org_id: orgId } },
      body: {
        org_name: String(f.get("org_name")).trim(),
        use_case: useCase,
        language,
        business_description: String(f.get("business_description") ?? "").trim(),
        company_size: size,
        website: String(f.get("website") ?? "").trim(),
        job_title: String(f.get("job_title") ?? "").trim(),
        phone: String(f.get("phone") ?? "").trim(),
        // The checkbox is required, so the browser only submits once it is ticked.
        accept_terms: true,
      },
    });
    if (failed || !data) {
      setError(errorMessage(failed));
      setSaving(false);
      return;
    }
    await qc.invalidateQueries({ queryKey: qk.me });
    router.replace(`/orgs/${orgId}/playground?agent=${data.agent_id}&welcome=1`);
  }

  // A real 401 never gets here: useMe sends it to the sign-in page.
  if (meError && !me) return <MeLoadError onRetry={() => refetchMe()} retrying={meFetching} />;
  if (!me || done) return <Centered>Loading…</Centered>;
  if (!membership || membership.role !== "OWNER") {
    return (
      <Centered>
        <p>Only the owner of this workspace can set it up.</p>
        <Button variant="outline" nativeButton={false} render={<Link href="/" />}>Go back</Button>
      </Centered>
    );
  }

  const firstName = me.full_name.split(" ")[0];
  return (
    <main className="min-h-dvh bg-muted/50 px-4 py-8 sm:py-12">
      <div className="mx-auto w-full max-w-2xl">
        <div className="mb-8 flex items-center gap-3 font-heading text-lg font-bold tracking-tight">
          <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground shadow-sm">
            <AudioLines className="size-5" aria-hidden="true" />
          </span>
          Voice Agents
        </div>
        <h1 className="font-heading text-3xl font-extrabold tracking-tight sm:text-4xl">
          {firstName ? `Welcome, ${firstName}` : "Welcome"}. Set up your workspace.
        </h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">
          Tell us about your business. We build your first agent from your answers, so you can talk to it in a minute.
        </p>

        <form onSubmit={onSubmit} className="mt-8 space-y-8 rounded-2xl border bg-card p-5 shadow-xs sm:p-8">
          <div className="space-y-1.5">
            <Label htmlFor="org_name">Business or organization name</Label>
            <Input id="org_name" name="org_name" required minLength={2} maxLength={200} autoFocus autoComplete="organization" className="h-11" placeholder="e.g. Sharma Dental Clinic" />
            <p className="text-xs text-muted-foreground">Your agent introduces itself with this name.</p>
          </div>

          <fieldset className="space-y-2.5">
            <legend className="text-sm font-medium">What will you use the agent for?</legend>
            <div role="radiogroup" aria-label="Use case" className="grid gap-2.5 sm:grid-cols-2">
              {USE_CASES.map(({ value, label, hint, icon: Icon }) => {
                const active = useCase === value;
                return (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setUseCase(value)}
                    className={cn(
                      "flex items-start gap-3 rounded-xl border bg-background p-3.5 text-left transition-colors outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring",
                      active && "border-primary bg-primary/5 ring-1 ring-primary hover:bg-primary/10",
                    )}
                  >
                    <Icon className={cn("mt-0.5 size-5 shrink-0", active ? "text-primary" : "text-muted-foreground")} aria-hidden="true" />
                    <span>
                      <span className="block text-sm font-semibold">{label}</span>
                      <span className="block text-xs text-muted-foreground">{hint}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div className="space-y-2.5">
            <span className="text-sm font-medium">Which language should the agent speak?</span>
            <Segmented role="radiogroup" label="Agent language" value={language} onChange={setLanguage} options={LANGUAGES} className="flex w-full sm:w-auto" />
            <p className="text-xs text-muted-foreground">Hinglish switches between Hindi and English the way your callers do.</p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="business_description">
              Describe your business in a line <span className="font-normal text-muted-foreground">(optional)</span>
            </Label>
            <textarea
              id="business_description"
              name="business_description"
              maxLength={300}
              rows={3}
              placeholder="e.g. A dental clinic in Pune, open 10 am to 7 pm, closed on Sundays."
              className="w-full rounded-lg border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            <p className="text-xs text-muted-foreground">Your agent uses this to answer questions about you. Up to 300 characters.</p>
          </div>

          <details className="group rounded-xl border bg-background p-4">
            <summary className="cursor-pointer text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
              About you and your company <span className="font-normal text-muted-foreground">(optional)</span>
            </summary>
            <div className="mt-4 space-y-5">
              <div className="space-y-2.5">
                <span className="text-sm font-medium">Company size</span>
                <Segmented
                  role="radiogroup"
                  label="Company size"
                  value={size ?? ""}
                  onChange={(v) => setSize(v === "" ? null : (v as NonNullable<Form["company_size"]>))}
                  options={SIZES.map((s) => ({ value: s, label: s }))}
                  className="flex w-full sm:w-auto"
                />
              </div>
              <div className="grid gap-5 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="job_title">Your role</Label>
                  <Input id="job_title" name="job_title" maxLength={100} autoComplete="organization-title" placeholder="e.g. Founder" />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="phone">Phone number</Label>
                  <Input id="phone" name="phone" type="tel" maxLength={32} pattern="\+?[0-9 ()\-]{7,32}" autoComplete="tel" placeholder="+91 98765 43210" />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="website">Website</Label>
                <Input id="website" name="website" maxLength={200} autoComplete="url" placeholder="e.g. sharmadental.in" />
              </div>
            </div>
          </details>

          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" name="accept_terms" required className="mt-0.5 size-4 accent-primary" />
            <span>
              I agree to the{" "}
              <Link href="/terms" target="_blank" className="font-medium text-primary underline-offset-4 hover:underline">terms</Link>{" "}
              and{" "}
              <Link href="/privacy" target="_blank" className="font-medium text-primary underline-offset-4 hover:underline">privacy policy</Link>.
            </span>
          </label>

          {error && (
            <Alert variant="destructive">
              <AlertDescription role="alert">{error}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <button type="button" onClick={logout} className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
              Sign out
            </button>
            <Button type="submit" size="lg" disabled={saving} className="h-11 px-5">
              {saving && <Loader2 className="animate-spin" aria-hidden="true" />}
              Create my agent
            </Button>
          </div>
        </form>
      </div>
    </main>
  );
}

function Centered({ children }: { children: React.ReactNode }) {
  return <main className="flex min-h-dvh flex-col items-center justify-center gap-4 p-4 text-center text-muted-foreground">{children}</main>;
}

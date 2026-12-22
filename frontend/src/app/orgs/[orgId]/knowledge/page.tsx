"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileText, Library, Loader2, Plus, Search, Trash2, Type, UploadCloud, X } from "lucide-react";
import { Fragment, useState, type DragEvent, type FormEvent } from "react";
import { toast } from "sonner";

import { EmptyState, LoadError, PageHeader } from "@/components/shell/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useConfirm } from "@/components/ui/confirm";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { textareaClass } from "@/components/ui/fields";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage, unwrap, type KnowledgeBase } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { useKnowledgeBases } from "@/lib/queries/knowledge";
import { qk } from "@/lib/queries/keys";

const ACCEPT = [".pdf", ".txt", ".md", ".csv"];
const MAX_BYTES = 10 * 1024 * 1024;

export default function KnowledgePage() {
  const orgId = useOrgId()!;
  const canBuild = canBuildAgents(useMyRole(orgId));
  const qc = useQueryClient();
  const path = { org_id: orgId };
  const [creating, setCreating] = useState(false);

  const { data: kbs, isLoading, isError, refetch } = useKnowledgeBases(orgId);
  const refresh = () => qc.invalidateQueries({ queryKey: qk.knowledge.list(orgId) });

  const create = useMutation({
    mutationFn: async (f: FormData) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/knowledge-bases", {
          params: { path },
          body: { name: String(f.get("name")), description: String(f.get("description") ?? "") },
        }),
      ),
    onSuccess: () => {
      refresh();
      setCreating(false);
      toast.success("Knowledge base created. Add documents to it next.");
    },
    onError: (e) => toast.error(e.message),
  });

  const newButton = canBuild && (
    <Button size="lg" onClick={() => setCreating(true)}>
      <Plus /> New knowledge base
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Knowledge"
        description="Upload documents and FAQs. Agents search them during a call to answer questions about your business."
        action={kbs?.length ? newButton : undefined}
      />

      <Dialog open={creating} onOpenChange={setCreating}>
        <DialogContent className="sm:max-w-md">
          <form
            className="grid gap-4"
            onSubmit={(e: FormEvent<HTMLFormElement>) => {
              e.preventDefault();
              create.mutate(new FormData(e.currentTarget));
            }}
          >
            <DialogHeader>
              <DialogTitle className="font-heading text-lg">New knowledge base</DialogTitle>
              <DialogDescription>A group of documents an agent can search, such as a product FAQ or a price list.</DialogDescription>
            </DialogHeader>
            <div className="space-y-1.5">
              <Label htmlFor="kb-name">Name</Label>
              <Input id="kb-name" name="name" required maxLength={120} placeholder="Product FAQ" autoFocus />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="kb-description">Description (optional)</Label>
              <Input id="kb-description" name="description" maxLength={500} placeholder="Answers about plans, prices and refunds" />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreating(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending && <Loader2 className="animate-spin" />} Create
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {!kbs && isError && <LoadError title="Knowledge bases couldn’t load." retry={() => void refetch()} />}
      {isLoading && <Skeleton className="h-72 rounded-xl" />}
      {kbs?.length === 0 && (
        <EmptyState
          icon={Library}
          title="No knowledge bases yet"
          description="Create one, drop in your FAQ or brochure, and attach it to an agent so it can answer questions on calls."
          action={newButton}
        />
      )}
      <div className="space-y-6">
        {kbs?.map((kb) => (
          <KbCard key={kb.id} kb={kb} orgId={orgId} canBuild={canBuild} onChange={refresh} />
        ))}
      </div>
    </>
  );
}

function KbCard({ kb, orgId, canBuild, onChange }: { kb: KnowledgeBase; orgId: string; canBuild: boolean; onChange: () => void }) {
  const confirm = useConfirm();
  const path = { org_id: orgId, kb_id: kb.id };
  const [dragging, setDragging] = useState(false);
  const [pasting, setPasting] = useState(false);
  const [uploading, setUploading] = useState<string | null>(null);
  const semantic = kb.embedding_model.startsWith("openai");
  const parts = kb.documents.reduce((n, d) => n + d.chunks, 0);

  async function uploadFiles(files: File[]) {
    for (const file of files) {
      const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
      if (!ACCEPT.includes(ext)) {
        toast.error(`${file.name}: use a PDF, .txt, .md or .csv file`);
        continue;
      }
      if (file.size > MAX_BYTES) {
        toast.error(`${file.name} is over 10 MB`);
        continue;
      }
      setUploading(file.name);
      try {
        const form = new FormData();
        form.append("file", file);
        const r = await fetch(`/api/backend/v1/orgs/${orgId}/knowledge-bases/${kb.id}/documents`, { method: "POST", body: form });
        if (!r.ok) throw new Error(errorMessage(await r.json().catch(() => null)));
        toast.success(`${file.name} added`);
      } catch (e) {
        toast.error(`${file.name}: ${(e as Error).message}`);
      }
    }
    setUploading(null);
    onChange();
  }

  function onDrop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setDragging(false);
    if (!uploading) uploadFiles(Array.from(e.dataTransfer.files));
  }

  const addText = useMutation({
    mutationFn: async (f: FormData) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/knowledge-bases/{kb_id}/text", {
          params: { path },
          body: { title: String(f.get("title")), text: String(f.get("text")) },
        }),
      ),
    onSuccess: () => {
      onChange();
      setPasting(false);
      toast.success("Text added");
    },
  });

  const removeDoc = useMutation({
    mutationFn: async (source: string) =>
      unwrap(await api.DELETE("/v1/orgs/{org_id}/knowledge-bases/{kb_id}/documents", { params: { path, query: { source } } })),
    onSuccess: onChange,
    onError: (e) => toast.error(e.message),
  });

  const removeKb = useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/v1/orgs/{org_id}/knowledge-bases/{kb_id}", { params: { path } })),
    onSuccess: onChange,
    onError: (e) => toast.error(e.message),
  });

  return (
    <Card className="overflow-hidden p-0">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b px-5 py-4">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary">
            <Library className="size-5" />
          </span>
          <div className="min-w-0">
            <h2 className="font-heading text-lg font-bold">{kb.name}</h2>
            <p className="text-sm text-muted-foreground">{kb.description || "No description"}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge variant="secondary">
                {kb.documents.length} {kb.documents.length === 1 ? "document" : "documents"} · {parts} parts
              </Badge>
              <Badge
                variant="outline"
                title={
                  semantic
                    ? "Finds passages by meaning, even with different words."
                    : "Finds passages that share words with the question. Add an OpenAI key for search by meaning."
                }
              >
                {semantic ? "Search by meaning" : "Keyword search"}
              </Badge>
            </div>
          </div>
        </div>
        {canBuild && (
          <Button
            variant="ghost"
            size="sm"
            className="text-muted-foreground hover:text-destructive"
            onClick={async () =>
              (await confirm({
                title: `Delete "${kb.name}"?`,
                description: "Its documents are deleted too, and agents using it can no longer look things up in it.",
                action: "Delete knowledge base",
              })) && removeKb.mutate()
            }
          >
            <Trash2 /> Delete
          </Button>
        )}
      </div>

      <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:divide-x">
        <div className="space-y-4 p-5">
          <h3 className="text-sm font-semibold">Documents</h3>
          {kb.documents.length === 0 ? (
            <p className="text-sm text-muted-foreground">No documents yet.</p>
          ) : (
            <ul className="divide-y rounded-lg border text-sm">
              {kb.documents.map((d) => (
                <li key={d.source} className="flex min-h-11 items-center gap-3 px-3 py-2">
                  <FileText className="size-4 shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate" title={d.source}>
                    {d.source}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground tabular-nums">{d.chunks} parts</span>
                  {canBuild && (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove ${d.source}`}
                      disabled={removeDoc.isPending}
                      onClick={() => removeDoc.mutate(d.source)}
                    >
                      <X />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}

          {canBuild && (
            <>
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
                className={cn(
                  "flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-6 text-center text-sm transition-colors hover:border-primary/50 hover:bg-primary/[0.03] has-focus-visible:ring-2 has-focus-visible:ring-ring",
                  dragging && "border-primary bg-primary/[0.06]",
                  uploading && "pointer-events-none opacity-70",
                )}
              >
                {uploading ? (
                  <Loader2 className="size-6 animate-spin text-primary" />
                ) : (
                  <UploadCloud className="size-6 text-primary" />
                )}
                <span className="font-medium">
                  {uploading ? `Adding ${uploading}…` : dragging ? "Drop to upload" : "Drop files here or click to choose"}
                </span>
                <span className="text-xs text-muted-foreground">PDF, .txt, .md or .csv, up to 10 MB each</span>
                <input
                  type="file"
                  multiple
                  accept={ACCEPT.join(",")}
                  className="sr-only"
                  disabled={!!uploading}
                  onChange={(e) => {
                    const files = Array.from(e.target.files ?? []);
                    e.target.value = "";
                    if (files.length) uploadFiles(files);
                  }}
                />
              </label>

              <Dialog open={pasting} onOpenChange={(open) => {
                if (!addText.isPending) {
                  addText.reset();
                  setPasting(open);
                }
              }}>
                <DialogTrigger render={<Button variant="outline" size="sm" />}>
                  <Type /> Paste text instead
                </DialogTrigger>
                <DialogContent className="sm:max-w-lg">
                  <DialogHeader className="pr-8">
                    <DialogTitle>Add text</DialogTitle>
                    <DialogDescription className="break-words">Add a document to {kb.name}.</DialogDescription>
                  </DialogHeader>
                  <form className="grid gap-4" onSubmit={(e) => {
                    e.preventDefault();
                    addText.mutate(new FormData(e.currentTarget));
                  }}>
                    <label className="grid gap-1">Title
                      <Input name="title" required maxLength={300} placeholder="Opening hours" />
                    </label>
                    <label className="grid gap-1">Text
                      <textarea name="text" required rows={6} className={textareaClass}
                        placeholder={"Q: What are your opening hours?\nA: Monday to Saturday, 9 to 6."} />
                    </label>
                    {addText.error && <p role="alert" className="text-destructive">{addText.error.message}</p>}
                    <DialogFooter>
                      <DialogClose render={<Button type="button" variant="outline" disabled={addText.isPending} />}>Cancel</DialogClose>
                      <Button type="submit" disabled={addText.isPending}>Add text</Button>
                    </DialogFooter>
                  </form>
                </DialogContent>
              </Dialog>
            </>
          )}
        </div>

        <SearchPanel orgId={orgId} kbId={kb.id} empty={kb.documents.length === 0} />
      </div>
    </Card>
  );
}

type Hit = { source: string; text: string; score: number };

function SearchPanel({ orgId, kbId, empty }: { orgId: string; kbId: string; empty: boolean }) {
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState("");
  const search = useMutation({
    mutationFn: async (q: string) =>
      unwrap(
        await api.POST("/v1/orgs/{org_id}/knowledge-bases/{kb_id}/search", {
          params: { path: { org_id: orgId, kb_id: kbId } },
          body: { query: q },
        }),
      ) as Hit[],
    onSuccess: (_, q) => setAsked(q),
    onError: (e) => toast.error(e.message),
  });
  const hits = search.data;
  const words = asked
    .toLowerCase()
    .split(/\W+/)
    .filter((w) => w.length > 2);

  return (
    <div className="space-y-4 bg-muted/30 p-5">
      <div>
        <h3 className="text-sm font-semibold">Try a question</h3>
        <p className="text-xs text-muted-foreground">See which passages the agent would read before answering.</p>
      </div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (query.trim()) search.mutate(query.trim());
        }}
      >
        <label className="relative flex-1">
          <span className="sr-only">Question</span>
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="What are your opening hours?"
            className="h-9 bg-background pl-8"
            disabled={empty}
          />
        </label>
        <Button type="submit" disabled={empty || search.isPending || !query.trim()}>
          {search.isPending ? <Loader2 className="animate-spin" /> : "Search"}
        </Button>
      </form>
      {empty && <p className="text-sm text-muted-foreground">Add a document first.</p>}
      {hits?.length === 0 && (
        <p className="rounded-lg border border-dashed bg-background p-4 text-sm text-muted-foreground">
          Nothing relevant found. The agent would say it does not know.
        </p>
      )}
      {hits && hits.length > 0 && (
        <ol className="space-y-3">
          {hits.map((h, i) => (
            <li key={i} className="rounded-lg border bg-background p-3 text-sm">
              <div className="mb-2 flex items-center gap-3">
                <span className="min-w-0 flex-1 truncate text-xs font-medium text-muted-foreground">{h.source}</span>
                <span className="flex items-center gap-2 text-xs tabular-nums" title="How closely this passage matches the question">
                  <span className="h-1.5 w-16 overflow-hidden rounded-full bg-muted">
                    <span className="block h-full rounded-full bg-primary" style={{ width: `${Math.round(h.score * 100)}%` }} />
                  </span>
                  {Math.round(h.score * 100)}%
                </span>
              </div>
              <p className="line-clamp-5 leading-relaxed">
                <Highlight text={h.text} words={words} />
              </p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

/** Marks the words of the question inside a passage. */
function Highlight({ text, words }: { text: string; words: string[] }) {
  if (words.length === 0) return <>{text}</>;
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = text.split(new RegExp(`(\\b(?:${escaped.join("|")})\\w*)`, "gi"));
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 1 ? (
          <mark key={i} className="rounded-sm bg-primary/15 px-0.5 text-foreground">
            {p}
          </mark>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </>
  );
}

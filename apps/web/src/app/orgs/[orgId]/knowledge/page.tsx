"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/shell/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage, unwrap, type KnowledgeBase } from "@/lib/api/client";
import { canBuildAgents, useMyRole, useOrgId } from "@/lib/hooks";

const fieldClass = "w-full rounded-md border bg-background px-3 py-2 text-sm";

export default function KnowledgePage() {
  const orgId = useOrgId()!;
  const canBuild = canBuildAgents(useMyRole(orgId));
  const qc = useQueryClient();
  const path = { org_id: orgId };

  const { data: kbs, isLoading } = useQuery({
    queryKey: ["kbs", orgId],
    queryFn: async () => unwrap(await api.GET("/v1/orgs/{org_id}/knowledge-bases", { params: { path } })),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["kbs", orgId] });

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
      toast.success("Knowledge base created");
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <PageHeader
        title="Knowledge"
        description="Upload documents and FAQs. Agents search them during a call to answer questions about your business."
      />
      <div className="space-y-6">
        {canBuild && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">New knowledge base</CardTitle>
            </CardHeader>
            <CardContent>
              <form
                className="flex flex-wrap items-end gap-3"
                onSubmit={(e: FormEvent<HTMLFormElement>) => {
                  e.preventDefault();
                  create.mutate(new FormData(e.currentTarget));
                  e.currentTarget.reset();
                }}
              >
                <div className="space-y-1">
                  <Label htmlFor="name">Name</Label>
                  <Input id="name" name="name" required maxLength={120} placeholder="Product FAQ" />
                </div>
                <div className="min-w-64 flex-1 space-y-1">
                  <Label htmlFor="description">Description (optional)</Label>
                  <Input id="description" name="description" maxLength={500} />
                </div>
                <Button type="submit" disabled={create.isPending}>
                  Create
                </Button>
              </form>
            </CardContent>
          </Card>
        )}
        {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {kbs?.length === 0 && <p className="text-sm text-muted-foreground">No knowledge bases yet.</p>}
        {kbs?.map((kb) => (
          <KbCard key={kb.id} kb={kb} orgId={orgId} canBuild={canBuild} onChange={refresh} />
        ))}
      </div>
    </>
  );
}

function KbCard({ kb, orgId, canBuild, onChange }: { kb: KnowledgeBase; orgId: string; canBuild: boolean; onChange: () => void }) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<{ source: string; text: string; score: number }[] | null>(null);
  const path = { org_id: orgId, kb_id: kb.id };

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      const r = await fetch(`/api/backend/v1/orgs/${orgId}/knowledge-bases/${kb.id}/documents`, { method: "POST", body: form });
      if (!r.ok) throw new Error(errorMessage(await r.json().catch(() => null)));
    },
    onSuccess: () => {
      onChange();
      toast.success("Document added");
    },
    onError: (e) => toast.error(e.message),
  });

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
      toast.success("Text added");
    },
    onError: (e) => toast.error(e.message),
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

  const search = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/v1/orgs/{org_id}/knowledge-bases/{kb_id}/search", { params: { path }, body: { query } })),
    onSuccess: setHits,
    onError: (e) => toast.error(e.message),
  });

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle className="text-base">{kb.name}</CardTitle>
          <CardDescription>
            {kb.description || "No description"} · search: {kb.embedding_model.startsWith("openai") ? "AI embeddings" : "keyword matching"}
          </CardDescription>
        </div>
        {canBuild && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => window.confirm(`Delete "${kb.name}" and its documents? Agents using it lose access.`) && removeKb.mutate()}
          >
            Delete
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <ul className="space-y-1">
          {kb.documents.length === 0 && <li className="text-muted-foreground">No documents yet.</li>}
          {kb.documents.map((d) => (
            <li key={d.source} className="flex items-center justify-between">
              <span>
                {d.source} <span className="text-muted-foreground">({d.chunks} parts)</span>
              </span>
              {canBuild && (
                <Button variant="link" size="sm" onClick={() => removeDoc.mutate(d.source)}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
        {canBuild && (
          <div className="space-y-3">
            <div>
              <Label htmlFor={`file-${kb.id}`}>Upload PDF, .txt, .md or .csv (up to 10 MB)</Label>
              <input
                id={`file-${kb.id}`}
                type="file"
                accept=".pdf,.txt,.md,.csv"
                disabled={upload.isPending}
                className="mt-1 block"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) upload.mutate(file);
                  e.target.value = "";
                }}
              />
            </div>
            <form
              className="space-y-2"
              onSubmit={(e: FormEvent<HTMLFormElement>) => {
                e.preventDefault();
                addText.mutate(new FormData(e.currentTarget));
                e.currentTarget.reset();
              }}
            >
              <Label htmlFor={`title-${kb.id}`}>Or paste text, such as an FAQ</Label>
              <Input id={`title-${kb.id}`} name="title" required maxLength={300} placeholder="Title" />
              <textarea name="text" required rows={4} className={fieldClass} placeholder="Q: What are your opening hours?&#10;A: Monday to Saturday, 9 to 6." />
              <Button type="submit" variant="outline" size="sm" disabled={addText.isPending}>
                Add text
              </Button>
            </form>
          </div>
        )}
        <div className="space-y-2">
          <Label htmlFor={`q-${kb.id}`}>Try a question</Label>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (query.trim()) search.mutate();
            }}
          >
            <Input id={`q-${kb.id}`} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="What are your opening hours?" />
            <Button type="submit" variant="outline" disabled={search.isPending}>
              Search
            </Button>
          </form>
          {hits?.length === 0 && <p className="text-muted-foreground">Nothing relevant found.</p>}
          {hits?.map((h, i) => (
            <p key={i} className="rounded-md bg-muted p-2">
              <span className="text-xs text-muted-foreground">{h.source}</span>
              <br />
              {h.text}
            </p>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

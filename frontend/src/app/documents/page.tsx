"use client";

import { CheckSquare, ChevronDown, FileText, FileUp, ScanLine, Search, Trash2, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";

import { DocumentRow } from "@/components/documents/DocumentRow";
import { PageContainer } from "@/components/shell/AppShell";
import { ConfirmDialog, Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlays";
import { Button, Card, EmptyState, Input, PageHeader, Segmented, Skeleton } from "@/components/ui/primitives";
import { Api } from "@/lib/api";
import type { DocumentSummary } from "@/lib/types";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "review", label: "Needs review" },
  { value: "ready", label: "Ready" },
  { value: "approved", label: "Approved" },
  { value: "queued,processing", label: "Processing" },
  { value: "failed", label: "Failed" },
] as const;
type Filter = (typeof FILTERS)[number]["value"];

export default function DocumentsPage() {
  const [filter, setFilter] = React.useState<Filter>("all");
  const [q, setQ] = React.useState("");
  const [items, setItems] = React.useState<DocumentSummary[] | null>(null);
  const [total, setTotal] = React.useState(0);
  const [limit, setLimit] = React.useState(40);
  const [error, setError] = React.useState<string | null>(null);
  const [selecting, setSelecting] = React.useState(false);
  const [selected, setSelected] = React.useState<Set<string>>(new Set());
  const [confirm, setConfirm] = React.useState<"selected" | "all" | null>(null);
  const [deleting, setDeleting] = React.useState(false);

  // a different filter or search is a different list: drop a selection that may no longer be visible
  React.useEffect(() => setSelected(new Set()), [filter, q]);
  const stopSelecting = () => {
    setSelecting(false);
    setSelected(new Set());
  };
  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const filtered = filter !== "all" || !!q;
  const filterLabel = [filter !== "all" ? FILTERS.find((f) => f.value === filter)?.label : null, q ? `matching "${q}"` : null].filter(Boolean).join(", ");

  const runDelete = () => {
    if (!confirm) return;
    setDeleting(true);
    const body = confirm === "selected" ? { ids: [...selected] } : { all: true as const, status: filter === "all" ? undefined : filter, q: q || undefined };
    Api.bulkDeleteDocuments(body)
      .then((r) => {
        toast.success(`${r.deleted} document${r.deleted === 1 ? "" : "s"} deleted` + (r.skipped ? ` · ${r.skipped} still processing, skipped` : ""));
        setConfirm(null);
        stopSelecting();
        load();
      })
      .catch((e: Error) => toast.error(e.message))
      .finally(() => setDeleting(false));
  };

  const load = React.useCallback(() => {
    Api.documents({ status: filter === "all" ? undefined : filter, q: q || undefined, limit })
      .then((r) => {
        setItems(r.items);
        setTotal(r.total);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, [filter, q, limit]);

  React.useEffect(() => {
    const t = setTimeout(load, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, q]);

  React.useEffect(() => {
    if (!items?.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [items, load]);

  return (
    <PageContainer>
      <PageHeader
        title="Documents"
        description="Every scanned and uploaded document with its extraction status."
        actions={
          <>
            {items && items.length ? (
              selecting ? (
                <Button onClick={stopSelecting}>
                  <X className="size-4" /> Done
                </Button>
              ) : (
                <Menu>
                  <MenuTrigger asChild>
                    <Button>
                      <Trash2 className="size-4" /> Delete <ChevronDown className="size-3.5 text-muted" />
                    </Button>
                  </MenuTrigger>
                  <MenuContent>
                    <MenuItem icon={<CheckSquare />} onSelect={() => setSelecting(true)}>
                      Select documents…
                    </MenuItem>
                    <MenuItem icon={<Trash2 />} tone="danger" onSelect={() => setConfirm("all")}>
                      {filtered ? `Delete all ${total} in this view` : `Delete all ${total} documents`}
                    </MenuItem>
                  </MenuContent>
                </Menu>
              )
            ) : null}
            <Link href="/upload">
              <Button>
                <FileUp className="size-4" /> Upload
              </Button>
            </Link>
            <Link href="/scan">
              <Button variant="primary">
                <ScanLine className="size-4" /> Scan
              </Button>
            </Link>
          </>
        }
      />
      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative lg:w-80">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search vendor, number or file" className="pl-9" />
        </div>
        <div className="no-scrollbar overflow-x-auto">
          <Segmented stretch={false} value={filter} onChange={setFilter} options={FILTERS.map((f) => ({ value: f.value, label: f.label }))} />
        </div>
      </div>
      <Card className="overflow-hidden">
        {error ? <div className="px-5 py-4 text-[13.5px] text-bad">{error}</div> : null}
        {!items && !error ? (
          <div className="space-y-3 p-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : null}
        {items && items.length === 0 ? (
          <EmptyState
            icon={<FileText className="size-5" />}
            title={q || filter !== "all" ? "No matching documents" : "No documents yet"}
            description={q || filter !== "all" ? "Try another search or filter." : "Scan or upload an invoice, bill or price list to get started."}
            action={
              !q && filter === "all" ? (
                <Link href="/scan">
                  <Button variant="primary">
                    <ScanLine className="size-4" /> Scan a document
                  </Button>
                </Link>
              ) : null
            }
          />
        ) : null}
        {items && items.length ? (
          <div className="divide-y divide-border">
            {items.map((d) => (
              <DocumentRow key={d.id} doc={d} selectable={selecting} selected={selected.has(d.id)} onToggle={() => toggle(d.id)} />
            ))}
          </div>
        ) : null}
        {items && items.length < total ? (
          <div className="border-t border-border p-3 text-center">
            <Button variant="ghost" size="sm" onClick={() => setLimit((l) => l + 40)}>
              Load more ({total - items.length} remaining)
            </Button>
          </div>
        ) : null}
      </Card>

      {selecting ? (
        <div className="fixed inset-x-0 bottom-20 z-40 flex justify-center px-4 lg:bottom-6 lg:pl-[248px]">
          <div className="flex items-center gap-1.5 rounded-2xl border border-border bg-surface/95 p-1.5 pl-4 shadow-pop backdrop-blur animate-slide-up">
            <span className="mr-2 text-[13.5px] font-medium">{selected.size} selected</span>
            <Button size="sm" variant="ghost" onClick={() => setSelected(selected.size === items?.length ? new Set() : new Set(items?.map((d) => d.id)))}>
              {items && selected.size === items.length ? "Clear" : `Select ${items && items.length < total ? "loaded" : "all"}`}
            </Button>
            <Button size="sm" variant="ghost" className="text-bad hover:bg-bad-soft hover:text-bad" disabled={!selected.size} onClick={() => setConfirm("selected")}>
              <Trash2 className="size-3.5" /> Delete
            </Button>
          </div>
        </div>
      ) : null}

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(v) => !v && !deleting && setConfirm(null)}
        title={confirm === "all" ? `Delete all ${total} document${total === 1 ? "" : "s"}${filtered ? " in this view" : ""}?` : `Delete ${selected.size} document${selected.size === 1 ? "" : "s"}?`}
        description={
          <>
            {confirm === "all" && filtered ? <p className="mb-2">Everything matching <b>{filterLabel}</b> will be deleted, including documents not loaded on screen.</p> : null}
            The documents, their scanned pages and extracted data are removed for good. This can&apos;t be undone. Documents still being processed are skipped.
          </>
        }
        confirmLabel="Delete"
        loading={deleting}
        onConfirm={runDelete}
      />
    </PageContainer>
  );
}

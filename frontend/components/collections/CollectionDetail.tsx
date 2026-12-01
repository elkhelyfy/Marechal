"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Download,
  FileText,
  Loader2,
  RefreshCw,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { ENV_LABEL, useEnv } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { useActivity } from "@/components/ActivityProvider";
import { AddDataPanel } from "@/components/collections/AddDataPanel";
import { IndexingPanel } from "@/components/collections/IndexingPanel";
import { ApiError, documents as documentsApi } from "@/lib/api";
import { Badge, Button } from "@/components/ui";
import {
  STATE_TONE,
  documentState,
  stateLabel,
} from "@/lib/document-state";
import type {
  Collection,
  CollectionDocument,
  DocumentStatus,
  EnvironmentKind,
} from "@/lib/types";

const PAGE_SIZE = 50;

function isTerminal(status: DocumentStatus): boolean {
  return status === "done" || status === "failed";
}

function merge(
  current: CollectionDocument[],
  incoming: CollectionDocument[],
): CollectionDocument[] {
  const fresh = new Map(incoming.map((d) => [d.id, d]));
  const known = new Set(current.map((d) => d.id));
  const added = incoming.filter((d) => !known.has(d.id)).reverse();
  return [...added, ...current.map((d) => fresh.get(d.id) ?? d)];
}

export function CollectionDetail({
  collection,
  onBack,
}: {
  collection: Collection;
  onBack: () => void;
}) {
  const { env } = useEnv();
  const { can } = useSession();
  const { documents: inFlightEverywhere } = useActivity();
  const [documents, setDocuments] = useState<CollectionDocument[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inFlightHere = inFlightEverywhere
    .filter((d) => d.collection_name === collection.name)
    .map((d) => `${d.id}:${d.status}`)
    .join("|");

  const syncNewest = useCallback(async () => {
    try {
      const page = await documentsApi.list(env, collection.name, { limit: PAGE_SIZE });
      setDocuments((current) =>
        current === null ? page.documents : merge(current, page.documents),
      );
      setCursor((current) => (current === null ? page.next_cursor : current));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load documents.");
      setDocuments((current) => current ?? []);
    }
  }, [env, collection.name]);

  useEffect(() => {
    void (async () => {
      await syncNewest();
    })();
  }, [syncNewest, inFlightHere]);

  function reload() {
    setDocuments(null);
    setCursor(null);
    setLoading(true);
    void (async () => {
      await syncNewest();
      setLoading(false);
    })();
  }

  function loadMore() {
    if (cursor === null) return;
    setLoading(true);
    void (async () => {
      try {
        const page = await documentsApi.list(env, collection.name, {
          limit: PAGE_SIZE,
          cursor,
        });
        setDocuments((current) => merge(current ?? [], page.documents));
        setCursor(page.next_cursor);
        setError(null);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not load more documents.");
      } finally {
        setLoading(false);
      }
    })();
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4">
        <button
          type="button"
          onClick={onBack}
          aria-label="Back to collections"
          className="grid h-8 w-8 place-items-center rounded-md text-muted hover:bg-panel cursor-pointer"
        >
          <ArrowLeft className="h-4 w-4" />
        </button>
        <span className="min-w-0 truncate font-bold text-ink">
          {collection.title ?? collection.name}
        </span>
        <span className="min-w-0 truncate font-mono text-xs text-muted">
          {collection.name}
        </span>
        <Badge tone="gray">{ENV_LABEL[env]}</Badge>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-6 overflow-y-auto scroll-thin p-6 lg:grid-cols-5 lg:overflow-hidden">
        <div className="flex min-h-0 flex-col gap-5 lg:col-span-3 lg:h-full">
          {can("document:write") ? (
            <div className="shrink-0">
              <AddDataPanel
                env={env}
                collectionName={collection.name}
                onIngested={() => void syncNewest()}
              />
            </div>
          ) : (
            <p className="shrink-0 rounded-lg border border-line bg-panel px-3.5 py-3 text-sm text-muted">
              Your role cannot add documents to a collection.
            </p>
          )}

          <div className="min-h-0 flex-1">
            <DocumentList
              env={env}
              collectionName={collection.name}
              documents={documents}
              error={error}
              loading={loading}
              hasMore={cursor !== null}
              onLoadMore={loadMore}
              onReload={reload}
              onChanged={(next) =>
                setDocuments((current) => merge(current ?? [], [next]))
              }
              onRemoved={(id) =>
                setDocuments((current) => (current ?? []).filter((d) => d.id !== id))
              }
            />
          </div>
        </div>

        <section className="flex min-h-0 flex-col lg:col-span-2 lg:h-full max-lg:h-[30rem]">
          <IndexingPanel collectionName={collection.name} />
        </section>
      </div>
    </div>
  );
}

function DocumentList({
  env,
  collectionName,
  documents,
  error,
  loading,
  hasMore,
  onLoadMore,
  onReload,
  onChanged,
  onRemoved,
}: {
  env: EnvironmentKind;
  collectionName: string;
  documents: CollectionDocument[] | null;
  error: string | null;
  loading: boolean;
  hasMore: boolean;
  onLoadMore: () => void;
  onReload: () => void;
  onChanged: (document: CollectionDocument) => void;
  onRemoved: (id: string) => void;
}) {
  const indexed = documents?.filter((d) => d.status === "done") ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-white">
      <div className="flex shrink-0 items-center gap-3 border-b border-line px-4 py-3">
        <span className="text-sm font-bold text-ink">Files</span>
        {documents !== null && documents.length > 0 && (
          <span className="min-w-0 truncate text-xs text-muted">
            {indexed.length}/{documents.length} file
            {documents.length === 1 ? "" : "s"} searchable
          </span>
        )}
        <button
          type="button"
          onClick={onReload}
          disabled={loading}
          className="ml-auto flex shrink-0 items-center gap-1.5 text-xs font-semibold text-muted hover:text-brand disabled:opacity-50 cursor-pointer"
        >
          <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
          Refresh
        </button>
      </div>

      {documents === null ? (
        <div className="flex min-h-[12rem] flex-1 items-center justify-center gap-2 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading documents…
        </div>
      ) : documents.length === 0 ? (
        <div className="grid min-h-[12rem] flex-1 place-content-center px-6 py-10 text-center">
          <FileText className="mx-auto h-8 w-8 text-faint" strokeWidth={1.5} />
          <p className="mt-2 font-semibold text-ink">No files loaded</p>
          <p className="mx-auto mt-1 max-w-sm text-sm text-muted">
            {error ?? "Upload a file above to get started."}
          </p>
        </div>
      ) : (
        <ul className="scroll-thin min-h-0 flex-1 divide-y divide-line overflow-y-auto">
          {documents.map((document) => (
            <DocumentRow
              key={document.id}
              env={env}
              collectionName={collectionName}
              document={document}
              onChanged={onChanged}
              onRemoved={onRemoved}
            />
          ))}
        </ul>
      )}

      {error !== null && documents !== null && documents.length > 0 && (
        <p className="flex shrink-0 items-center gap-2 border-t border-line px-4 py-2.5 text-xs text-danger">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          {error}
        </p>
      )}
      {hasMore && (
        <div className="shrink-0 border-t border-line px-4 py-2.5">
          <Button variant="ghost" size="sm" onClick={onLoadMore} disabled={loading}>
            {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Load more
          </Button>
        </div>
      )}
    </div>
  );
}

function DocumentRow({
  env,
  collectionName,
  document: row,
  onChanged,
  onRemoved,
}: {
  env: EnvironmentKind;
  collectionName: string;
  document: CollectionDocument;
  onChanged: (document: CollectionDocument) => void;
  onRemoved: (id: string) => void;
}) {
  const { can } = useSession();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const inFlight = !isTerminal(row.status) && row.status !== "pending";

  async function act(work: () => Promise<void>) {
    setBusy(true);
    setActionError(null);
    try {
      await work();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  const download = () =>
    act(async () => {
      const signed = await documentsApi.downloadUrl(env, collectionName, row.id);
      window.location.assign(signed.url);
    });

  const reindex = () =>
    act(async () => {
      onChanged(
        await documentsApi.index(env, collectionName, row.id, row.status === "done"),
      );
    });

  const remove = () =>
    act(async () => {
      await documentsApi.remove(env, collectionName, row.id);
      onRemoved(row.id);
    });

  return (
    <li className="px-4 py-3">
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink">
          {row.filename}
        </span>
        <Badge tone={STATE_TONE[documentState(row)]}>
          {inFlight && <Loader2 className="h-2.5 w-2.5 animate-spin" />}
          {stateLabel(row)}
        </Badge>
      </div>

      <div className="mt-1 flex items-center gap-2">
        <p className="min-w-0 flex-1 truncate text-[11px] text-faint">
          {row.size_bytes === null
            ? "unknown size"
            : `${Math.max(1, Math.round(row.size_bytes / 1024))} KB`}
          {row.page_count !== null && ` · ${row.page_count} pages`}
          {row.indexed_at !== null && " · indexed"}
        </p>

        {busy ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin text-faint" />
        ) : (
          <div className="flex shrink-0 items-center gap-1">
            {can("document:read") && (
              <RowAction label={`Download ${row.filename}`} onClick={download}>
                <Download className="h-3.5 w-3.5" />
              </RowAction>
            )}
            {can("document:write") && !inFlight && (
              <RowAction
                label={
                  row.status === "done"
                    ? `Re-index ${row.filename}`
                    : `Index ${row.filename}`
                }
                onClick={reindex}
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </RowAction>
            )}
            {can("document:delete") && (
              <RowAction
                label={`Delete ${row.filename}`}
                onClick={() => setConfirming(true)}
                danger
              >
                <Trash2 className="h-3.5 w-3.5" />
              </RowAction>
            )}
          </div>
        )}
      </div>

      {confirming && (
        <div className="mt-2 flex items-center gap-2 rounded-md bg-panel px-2.5 py-2">
          <span className="flex-1 text-[11px] text-muted">
            Delete this document? The file can be uploaded again afterwards.
          </span>
          <Button
            variant="danger"
            size="sm"
            onClick={() => {
              setConfirming(false);
              void remove();
            }}
          >
            Delete
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
        </div>
      )}

      {(row.error_reason !== null || actionError !== null) && (
        <p
          className={
            actionError === null && documentState(row) === "partial"
              ? "mt-1 flex items-start gap-1.5 text-[11px] text-warn"
              : "mt-1 flex items-start gap-1.5 text-[11px] text-danger"
          }
        >
          {actionError === null && documentState(row) === "partial" ? (
            <AlertTriangle className="mt-px h-3 w-3 shrink-0" />
          ) : (
            <X className="mt-px h-3 w-3 shrink-0" />
          )}
          {actionError ?? row.error_reason}
        </p>
      )}
    </li>
  );
}

function RowAction({
  label,
  onClick,
  danger,
  children,
}: {
  label: string;
  onClick: () => void;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className={
        danger
          ? "grid h-6 w-6 place-items-center rounded text-faint hover:bg-danger/10 hover:text-danger cursor-pointer"
          : "grid h-6 w-6 place-items-center rounded text-faint hover:bg-panel hover:text-brand cursor-pointer"
      }
    >
      {children}
    </button>
  );
}

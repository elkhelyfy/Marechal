"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  Check,
  FolderOpen,
  Link2,
  Loader2,
  MoreHorizontal,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { ApiError, collections as collectionsApi } from "@/lib/api";
import { ENV_LABEL, useEnv, useEnvKinds } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { useActivity } from "@/components/ActivityProvider";
import { CreateCollectionView } from "@/components/collections/CreateCollectionView";
import { Button, EmptyState, Menu, Modal } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { Collection, EnvironmentKind } from "@/lib/types";

export function CollectionsPanel({
  selected,
  onSelect,
}: {
  selected?: string | null;
  onSelect?: (name: string) => void;
}) {
  const { env } = useEnv();
  const { can } = useSession();
  const { activeByCollection } = useActivity();
  const router = useRouter();
  const [collections, setCollections] = useState<Collection[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState("");
  const [deleting, setDeleting] = useState<Collection | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [promoting, setPromoting] = useState<string | null>(null);

  const canRead = can("collection:read");

  function forget(id: string) {
    setCollections((current) => (current ?? []).filter((c) => c.id !== id));
  }

  async function promote(collection: Collection, target: EnvironmentKind) {
    setPromoting(collection.id);
    setError(null);
    setNotice(null);
    try {
      await collectionsApi.promote(env, collection.name, target);
      forget(collection.id);
      setNotice(
        `${collection.title ?? collection.name} moved to ${ENV_LABEL[target]}.`,
      );
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : `Could not move ${collection.name} to ${ENV_LABEL[target]}.`,
      );
    } finally {
      setPromoting(null);
    }
  }

  useEffect(() => {
    if (!canRead) return;
    let cancelled = false;
    void (async () => {
      try {
        const list = await collectionsApi.list(env);
        if (cancelled) return;
        setCollections(list);
        setError(null);
      } catch (err) {
        if (cancelled) return;
        setError(
          err instanceof ApiError ? err.message : "Could not load collections.",
        );
        setCollections([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [canRead, env]);

  const filtered = useMemo(() => {
    if (collections === null) return null;
    const needle = query.trim().toLowerCase();
    if (needle === "") return collections;
    return collections.filter(
      (c) =>
        c.name.includes(needle) ||
        (c.title ?? "").toLowerCase().includes(needle),
    );
  }, [collections, query]);

  if (!canRead) {
    return (
      <div className="grid h-full place-items-center p-6">
        <p className="text-sm text-muted">
          Your role cannot view collections.
        </p>
      </div>
    );
  }

  if (creating) {
    return (
      <CreateCollectionView
        onCancel={() => setCreating(false)}
        onCreated={(created) => {
          router.push(`/collections/${created.name}`);
        }}
      />
    );
  }

  return (
    <div className="flex h-full flex-col overflow-y-auto scroll-thin">
      <div className="grid grid-cols-1 gap-4 p-6 sm:grid-cols-2">
        <ActionCard
          icon={<Plus className="h-5 w-5" />}
          title="New collection"
          subtitle="Upload files to create a new knowledge collection"
          disabled={!can("collection:create")}
          onClick={() => setCreating(true)}
        />
        <ActionCard
          icon={<Link2 className="h-5 w-5" />}
          title="Integrate apps"
          subtitle="Link external data sources"
          disabled
          onClick={() => {}}
        />
      </div>

      <div className="px-6">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search collections…"
            className="h-10 w-full rounded-lg border border-line bg-white pl-9 pr-3 text-sm placeholder:text-faint focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
          />
        </div>
      </div>

      {error && (
        <p className="mx-6 mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3.5 py-3 text-sm text-danger">
          {error}
        </p>
      )}

      {notice && (
        <p className="mx-6 mt-4 rounded-lg border border-green-200 bg-green-50 px-3.5 py-3 text-sm text-green-700">
          {notice} Switch environments in the toolbar to open it there.
        </p>
      )}

      <div className="p-6">
        {filtered === null ? (
          <div className="grid place-items-center py-16">
            <Loader2 className="h-5 w-5 animate-spin text-faint" />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={<FolderOpen className="h-8 w-8" strokeWidth={1.5} />}
            title={
              collections?.length === 0
                ? "No collections yet"
                : "Nothing matches that search"
            }
            description={
              collections?.length === 0
                ? "Create a collection to get started."
                : "Try a different name."
            }
          />
        ) : (
          <>
            <ul className="divide-y divide-line rounded-xl border border-line bg-white">
              {filtered.map((collection) => {
                const indexing = activeByCollection.get(collection.name) ?? 0;
                const isSelected = selected === collection.name;
                return (
                <li
                  key={collection.id}
                  className={cn(
                    "flex items-center",
                    isSelected && "bg-brand-soft/40",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => onSelect?.(collection.name)}
                    aria-pressed={isSelected}
                    className="flex min-w-0 flex-1 items-center gap-4 px-4 py-3.5 text-left hover:bg-panel/60 cursor-pointer"
                  >
                    <span
                      className={cn(
                        "relative grid h-10 w-10 shrink-0 place-items-center rounded-md bg-brand-soft text-brand",
                        indexing > 0 && "ring-2 ring-brand/40",
                      )}
                    >
                      <FolderOpen className="h-4 w-4" />
                      {isSelected && (
                        <span className="absolute -right-1 -top-1 grid h-4 w-4 place-items-center rounded-full bg-brand text-white ring-2 ring-white">
                          <Check className="h-2.5 w-2.5" strokeWidth={3} />
                        </span>
                      )}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-bold text-ink">
                        {collection.title ?? collection.name}
                      </span>
                      <span className="block truncate font-mono text-xs text-muted">
                        {collection.name}
                      </span>
                    </span>
                    {indexing > 0 && <IndexingPill count={indexing} />}
                    <span className="shrink-0 text-xs text-muted">
                      {collection.document_count} doc
                      {collection.document_count === 1 ? "" : "s"}
                    </span>
                  </button>
                  {promoting === collection.id ? (
                    <span className="grid h-8 w-8 shrink-0 place-items-center mr-2">
                      <Loader2 className="h-4 w-4 animate-spin text-faint" />
                    </span>
                  ) : (
                    <CollectionRowMenu
                      collection={collection}
                      onPromote={(target) => void promote(collection, target)}
                      onDelete={() => setDeleting(collection)}
                    />
                  )}
                </li>
                );
              })}
            </ul>
            <p className="mt-3 text-center text-xs text-faint">
              {filtered.length} collection{filtered.length === 1 ? "" : "s"}
            </p>
          </>
        )}
      </div>

      {deleting && (
        <DeleteCollectionModal
          collection={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            forget(deleting.id);
            setDeleting(null);
          }}
        />
      )}
    </div>
  );
}

function IndexingPill({ count }: { count: number }) {
  return (
    <span className="flex shrink-0 items-center gap-1.5 rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-bold text-brand">
      <span className="relative flex h-1.5 w-1.5">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand opacity-75" />
        <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-brand" />
      </span>
      {count} indexing
    </span>
  );
}

function CollectionRowMenu({
  collection,
  onPromote,
  onDelete,
}: {
  collection: Collection;
  onPromote: (target: EnvironmentKind) => void;
  onDelete: () => void;
}) {
  const { env } = useEnv();
  const { can } = useSession();
  const kinds = useEnvKinds();
  const here = kinds.indexOf(env);
  const router = useRouter();

  const items = [
    {
      label: "Open collection",
      icon: <FolderOpen className="h-3.5 w-3.5" />,
      onSelect: () => router.push(`/collections/${collection.name}`),
    },
    ...(can("env:promote")
      ? kinds.map((kind, i) => ({
          heading: i === 0 ? "Environment" : undefined,
          label: ENV_LABEL[kind],
          icon:
            i > here ? (
              <ArrowUp className="h-3.5 w-3.5" />
            ) : (
              <ArrowDown className="h-3.5 w-3.5" />
            ),
          onSelect: () => onPromote(kind),
          selected: kind === env,
        }))
      : []),
    ...(can("collection:delete")
      ? [
          {
            heading: "Danger zone",
            label: "Delete",
            icon: <Trash2 className="h-3.5 w-3.5" />,
            onSelect: onDelete,
            danger: true,
          },
        ]
      : []),
  ];

  return (
    <Menu
      className="mr-2"
      label={`Actions for ${collection.name}`}
      trigger={<MoreHorizontal className="h-4 w-4" />}
      items={items}
    />
  );
}

function DeleteCollectionModal({
  collection,
  onClose,
  onDeleted,
}: {
  collection: Collection;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { env } = useEnv();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await collectionsApi.remove(env, collection.name);
      onDeleted();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not delete the collection.",
      );
      setBusy(false);
    }
  }

  return (
    <Modal
      title={`Delete ${collection.title ?? collection.name}?`}
      description="The name is freed for reuse immediately. This cannot be undone."
      onClose={onClose}
    >
      <p className="font-mono text-xs text-faint">{collection.name}</p>

      {error && <p className="mt-3 text-sm text-danger">{error}</p>}

      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button variant="danger" disabled={busy} onClick={remove}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Delete
        </Button>
      </div>
    </Modal>
  );
}

function ActionCard({
  icon,
  title,
  subtitle,
  disabled,
  onClick,
}: {
  icon: React.ReactNode;
  title: string;
  subtitle: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cn(
        "group flex items-start gap-4 rounded-xl border border-line bg-white p-5 text-left",
        disabled ? "cursor-not-allowed opacity-60" : "card-lift cursor-pointer",
      )}
    >
      <span
        className={cn(
          "grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-cyan-soft to-brand-soft text-brand transition-transform",
          !disabled && "group-hover:scale-110",
        )}
      >
        {icon}
      </span>
      <span className="min-w-0">
        <span className="block font-display text-base font-bold text-ink">
          {title}
        </span>
        <span className="mt-0.5 block text-sm text-muted">{subtitle}</span>
      </span>
    </button>
  );
}

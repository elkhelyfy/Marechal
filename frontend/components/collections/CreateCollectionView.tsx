"use client";

import { useMemo, useState } from "react";
import { Loader2, X } from "lucide-react";
import { ApiError, collections as collectionsApi } from "@/lib/api";
import { collectionNameFrom, slugifyTitle } from "@/lib/collection-name";
import { ENV_LABEL, useEnv } from "@/components/EnvProvider";
import { Button, Input, Label, Textarea } from "@/components/ui";
import type { Collection } from "@/lib/types";

export function CreateCollectionView({
  onCancel,
  onCreated,
}: {
  onCancel: () => void;
  onCreated: (collection: Collection) => void;
}) {
  const { env } = useEnv();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const name = useMemo(() => collectionNameFrom(title), [title]);
  const slug = slugifyTitle(title);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (name === null) return;
    setBusy(true);
    setError(null);
    try {
      onCreated(
        await collectionsApi.create(env, {
          name,
          title: title.trim() || undefined,
          description: description.trim() || undefined,
        }),
      );
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not create the collection.",
      );
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-xl px-6 py-10">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="display-tight font-display text-xl font-bold text-ink">
            New collection
          </h2>
          <p className="mt-1 text-sm text-muted">
            Created in {ENV_LABEL[env].toLowerCase()}. Collections with the same
            name can exist in each environment.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          aria-label="Cancel"
          className="shrink-0 text-faint hover:text-ink cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <form onSubmit={submit} className="mt-6 space-y-5">
        <div>
          <Label>Display title</Label>
          <Input
            autoFocus
            required
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Enter a title for this collection…"
          />
        </div>

        <div>
          <Label>
            Collection name{" "}
            <span className="font-normal text-faint">
              (generated, immutable after creation)
            </span>
          </Label>
          <div className="flex h-11 items-center rounded-lg border border-line bg-canvas px-3.5 font-mono text-sm text-muted">
            {name ?? (
              <span className="font-sans text-faint">
                Waiting for a title with letters or numbers in it…
              </span>
            )}
          </div>
          {name !== null && (
            <p className="mt-1.5 text-xs text-faint">
              <span className="font-mono">{slug}</span> plus a random suffix, so a
              second collection can share this title without colliding.
            </p>
          )}
        </div>

        <div>
          <Label>
            Description <span className="font-normal text-faint">(optional)</span>
          </Label>
          <Textarea
            rows={3}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="What knowledge will be contained?"
          />
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}

        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy || name === null}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Create collection
          </Button>
        </div>
      </form>
    </div>
  );
}

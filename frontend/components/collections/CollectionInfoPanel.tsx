"use client";

import { useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { ApiError, collections as collectionsApi } from "@/lib/api";
import { useEnv } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { Button, Input, Label, Textarea } from "@/components/ui";
import type { Collection } from "@/lib/types";

export function CollectionInfoPanel({
  collection,
  onChanged,
}: {
  collection: Collection;
  onChanged: (collection: Collection) => void;
}) {
  const { env } = useEnv();
  const { can } = useSession();
  const [title, setTitle] = useState(collection.title ?? "");
  const [description, setDescription] = useState(collection.description ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const dirty =
    title !== (collection.title ?? "") ||
    description !== (collection.description ?? "");

  const canUpdate = can("collection:update");

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const updated = await collectionsApi.update(env, collection.name, {
        title: title.trim() === "" ? null : title.trim(),
        description: description.trim() === "" ? null : description.trim(),
      });
      onChanged(updated);
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save changes.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <Label>Display title</Label>
        <Input
          disabled={!canUpdate}
          maxLength={200}
          value={title}
          onChange={(e) => {
            setTitle(e.target.value);
            setSaved(false);
          }}
          placeholder={collection.name}
        />
      </div>

      <div>
        <Label>
          Collection name <span className="font-normal text-faint">(immutable)</span>
        </Label>
        <div className="flex h-11 items-center rounded-lg border border-line bg-canvas px-3.5 font-mono text-sm text-muted">
          {collection.name}
        </div>
      </div>

      <div>
        <Label>Description</Label>
        <Textarea
          disabled={!canUpdate}
          rows={3}
          maxLength={2000}
          value={description}
          onChange={(e) => {
            setDescription(e.target.value);
            setSaved(false);
          }}
          placeholder="What knowledge is contained?"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      {canUpdate && (
        <div className="flex items-center gap-3">
          <Button size="sm" onClick={save} disabled={!dirty || saving}>
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Save changes
          </Button>
          {saved && !dirty && (
            <span className="flex items-center gap-1.5 text-xs font-semibold text-brand">
              <Check className="h-3.5 w-3.5" />
              Saved
            </span>
          )}
        </div>
      )}
    </div>
  );
}

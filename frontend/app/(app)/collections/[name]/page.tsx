"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { FolderOpen, Loader2 } from "lucide-react";
import { ApiError, collections as collectionsApi } from "@/lib/api";
import { ENV_LABEL, useEnv } from "@/components/EnvProvider";
import { CollectionDetail } from "@/components/collections/CollectionDetail";
import { Button, EmptyState } from "@/components/ui";
import type { Collection } from "@/lib/types";

export default function CollectionPage() {
  const params = useParams<{ name: string }>();
  const router = useRouter();
  const { env } = useEnv();
  const [collection, setCollection] = useState<Collection | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing" | "error">(
    "loading",
  );
  const [error, setError] = useState<string | null>(null);

  const name = params.name;

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const found = await collectionsApi.get(env, name);
        if (cancelled) return;
        setCollection(found);
        setState("ready");
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setState("missing");
          return;
        }
        setError(
          err instanceof ApiError ? err.message : "Could not load the collection.",
        );
        setState("error");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [env, name]);

  if (state === "loading") {
    return (
      <div className="grid h-full place-items-center">
        <Loader2 className="h-5 w-5 animate-spin text-faint" />
      </div>
    );
  }

  if (state === "missing") {
    return (
      <div className="grid h-full place-items-center p-6">
        <EmptyState
          icon={<FolderOpen className="h-8 w-8" strokeWidth={1.5} />}
          title="Not in this environment"
          description={`No collection named "${name}" in ${ENV_LABEL[env].toLowerCase()}. The same name can exist in another environment — try switching.`}
          action={<Button onClick={() => router.push("/")}>Back to home</Button>}
        />
      </div>
    );
  }

  if (state === "error" || collection === null) {
    return (
      <div className="grid h-full place-items-center p-6">
        <div className="max-w-md text-center">
          <p className="text-sm text-danger">{error}</p>
          <div className="mt-4">
            <Button variant="outline" onClick={() => router.push("/")}>
              Back to home
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <CollectionDetail
      key={env}
      collection={collection}
      onBack={() => router.push("/")}
    />
  );
}

"use client";

import { useEffect, useState } from "react";
import { KeyRound, Loader2 } from "lucide-react";
import { ApiError, apiKeys as keysApi } from "@/lib/api";
import { ENV_ABBREVIATION, ENV_LABEL, useEnv } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { MintedKeyModal } from "@/components/MintedKeyModal";
import { Badge, Button, Modal } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { ApiKey, EnvironmentKind, MintedKey } from "@/lib/types";

const ENV_PILL: Record<EnvironmentKind, string> = {
  development: "border-line bg-white text-muted",
  staging: "border-amber-200 bg-amber-50 text-amber-700",
  production: "border-danger/30 bg-danger/5 text-danger",
};

const ENV_TONE: Record<EnvironmentKind, "cyan" | "purple" | "brand"> = {
  development: "cyan",
  staging: "purple",
  production: "brand",
};

export function ApiKeyPill() {
  const { env } = useEnv();
  const { can } = useSession();
  const canRead = can("key:read");
  const canCreate = can("key:create");
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [generating, setGenerating] = useState(false);
  const [minted, setMinted] = useState<MintedKey | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!canRead) return;
    let cancelled = false;
    void (async () => {
      try {
        const list = await keysApi.list({ env });
        if (!cancelled) setKeys(list);
      } catch {
        if (!cancelled) setKeys([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [canRead, env, reloadKey]);

  const current =
    keys === null || keys.length === 0
      ? null
      : [...keys].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];

  const shell = cn(
    "flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs font-semibold",
    ENV_PILL[env],
  );

  const contents = (
    <>
      <KeyRound className="h-3.5 w-3.5" />
      {keys === null ? (
        <span className="text-faint">loading…</span>
      ) : current ? (
        <span className="font-mono">{current.key_prefix}</span>
      ) : (
        <span>No key</span>
      )}
    </>
  );

  if (!canRead) return null;

  if (!canCreate) {
    return (
      <span
        className={shell}
        title={
          current
            ? `${ENV_LABEL[env]} key ${current.key_prefix}`
            : `No ${ENV_LABEL[env].toLowerCase()} key yet`
        }
      >
        {contents}
      </span>
    );
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setGenerating(true)}
        title={
          current
            ? `${ENV_LABEL[env]} key ${current.key_prefix} — generate another`
            : `No ${ENV_LABEL[env].toLowerCase()} key yet — generate one`
        }
        className={cn(
          shell,
          "transition-colors cursor-pointer hover:border-brand hover:text-brand",
        )}
      >
        {contents}
      </button>

      {generating && (
        <GenerateKeyModal
          env={env}
          hasExisting={current !== null}
          onClose={() => setGenerating(false)}
          onCreated={(key) => {
            setGenerating(false);
            setMinted(key);
            setReloadKey((k) => k + 1);
          }}
        />
      )}

      {minted && (
        <MintedKeyModal minted={minted} onDone={() => setMinted(null)} />
      )}
    </>
  );
}

function GenerateKeyModal({
  env,
  hasExisting,
  onClose,
  onCreated,
}: {
  env: EnvironmentKind;
  hasExisting: boolean;
  onClose: () => void;
  onCreated: (key: MintedKey) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      onCreated(await keysApi.create({ env }));
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not generate the key.",
      );
      setBusy(false);
    }
  }

  const label = ENV_LABEL[env];

  return (
    <Modal
      title="Generate new API key"
      onClose={onClose}
      className="max-w-md"
    >
      <div className="-mt-3 mb-4">
        <Badge tone={ENV_TONE[env]}>{ENV_ABBREVIATION[env]}</Badge>
      </div>

      <p className="text-sm text-muted">
        Generate a new {label.toLowerCase()} API key with full permissions.
        {hasExisting
          ? " Your existing keys keep working — retire them from the API keys page when nothing needs them."
          : " This environment has no key yet."}
      </p>

      {error && <p className="mt-3 text-sm text-danger">{error}</p>}

      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button onClick={generate} disabled={busy}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Generate {label} key
        </Button>
      </div>
    </Modal>
  );
}

"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Ban,
  Check,
  KeyRound,
  Loader2,
  MoreHorizontal,
  Pencil,
  Plus,
  Search,
} from "lucide-react";
import { ApiError, apiKeys as keysApi } from "@/lib/api";
import { useSession } from "@/components/SessionProvider";
import { useEnv } from "@/components/EnvProvider";
import { MintedKeyModal } from "@/components/MintedKeyModal";
import {
  Badge,
  Button,
  Card,
  CopyButton,
  EmptyState,
  Input,
  Label,
  Menu,
  Modal,
  PageTitle,
  ProgressBar,
  Segmented,
} from "@/components/ui";
import type { ApiKey, EnvironmentKind, KeyScope, MintedKey } from "@/lib/types";

const ENVIRONMENTS: EnvironmentKind[] = ["development", "staging", "production"];

const ENV_TONE: Record<EnvironmentKind, "cyan" | "purple" | "brand"> = {
  development: "cyan",
  staging: "purple",
  production: "brand",
};

const SCOPES: { value: KeyScope; title: string; description: string }[] = [
  { value: "query", title: "Query", description: "Read & search indexed data" },
  { value: "index", title: "Index", description: "Write, upload & index new data" },
];

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function ApiKeysPage() {
  const { me, can } = useSession();

  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [creating, setCreating] = useState(false);
  const [minted, setMinted] = useState<MintedKey | null>(null);
  const [renaming, setRenaming] = useState<ApiKey | null>(null);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);

  const canRead = can("key:read");
  const reload = () => setReloadKey((k) => k + 1);

  useEffect(() => {
    if (!canRead) return;

    let cancelled = false;
    void (async () => {
      try {
        const list = await keysApi.list();
        if (!cancelled) {
          setKeys(list);
          setError(null);
        }
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : "Could not load API keys.");
        setKeys([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [canRead, reloadKey]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle || !keys) return keys ?? [];
    return keys.filter(
      (key) =>
        key.name.toLowerCase().includes(needle) ||
        key.key_prefix.toLowerCase().includes(needle),
    );
  }, [keys, query]);

  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center border-b border-line px-8">
        <PageTitle>api keys</PageTitle>
      </header>

      <div className="mx-auto max-w-6xl px-8 py-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="space-y-3">
            <Card className="p-4">
              <p className="text-[11px] font-bold uppercase tracking-widest text-faint">
                Org Name
              </p>
              <p className="mt-1 text-sm font-semibold text-ink">
                {me?.org_name ?? "—"}
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-[11px] font-bold uppercase tracking-widest text-faint">
                Org ID
              </p>
              <div className="mt-1 flex items-center gap-2">
                <p className="font-mono text-sm text-ink">{me?.org_id ?? "—"}</p>
                {me && <CopyButton value={me.org_id} label="Copy organization ID" />}
              </div>
            </Card>
            {can("key:create") && (
              <Button className="w-fit" onClick={() => setCreating(true)}>
                <Plus className="h-4 w-4" />
                Create key
              </Button>
            )}
          </div>

          <Card>
            <p className="text-[11px] font-bold uppercase tracking-widest text-faint">
              Usage this period
            </p>
            <div className="mt-4 space-y-5">
              <UsageRow
                label="Indexing credits"
                value={0}
                max={500}
                note="0% used · Basic 0 · Advanced 0"
              />
              <UsageRow
                label="Queries"
                value={0}
                max={1000}
                note="1,000 included/mo, then $0.005 each"
              />
            </div>
          </Card>
        </div>

        <hr className="my-8 border-line" />

        {!canRead ? (
          <Card className="text-sm text-muted">
            Your role cannot read this organization&apos;s API keys. Ask an admin or
            owner — key prefixes and last-used times together map which systems are
            integrated.
          </Card>
        ) : (
          <>
            <div className="relative">
              <Search className="absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search keys…"
                className="h-11 w-full rounded-lg border border-line bg-white pl-10 pr-3 text-sm placeholder:text-faint focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
              />
            </div>

            {error && (
              <p className="mt-4 rounded-lg border border-danger/20 bg-danger/5 px-3.5 py-3 text-sm text-danger">
                {error}
              </p>
            )}

            {keys === null ? (
              <div className="mt-5 grid place-items-center rounded-xl border border-line py-16">
                <Loader2 className="h-5 w-5 animate-spin text-faint" />
              </div>
            ) : keys.length === 0 ? (
              <EmptyState
                className="mt-5"
                icon={<KeyRound className="h-8 w-8" strokeWidth={1.5} />}
                title="No API keys yet"
                description="Keys are created when you need them — one per deployment, scoped to one environment. Nothing was minted at signup."
                action={
                  can("key:create") && (
                    <Button onClick={() => setCreating(true)}>
                      <Plus className="h-4 w-4" />
                      Create key
                    </Button>
                  )
                }
              />
            ) : (
              <div className="mt-5 overflow-x-auto rounded-xl border border-line">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line bg-canvas/60 text-left text-[11px] font-bold uppercase tracking-widest text-faint">
                      <Th>Name</Th>
                      <Th>Environment</Th>
                      <Th>Permissions</Th>
                      <Th>Requests</Th>
                      <Th>Usage</Th>
                      <Th>Created</Th>
                      <th className="w-10" />
                    </tr>
                  </thead>
                  <tbody>
                    {visible.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="px-4 py-10 text-center text-muted">
                          No key matches “{query}”.
                        </td>
                      </tr>
                    ) : (
                      visible.map((key) => (
                        <KeyRow
                          key={key.id}
                          apiKey={key}
                          onRename={() => setRenaming(key)}
                          onRevoke={() => setRevoking(key)}
                        />
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}

        <div className="mt-10 border-t border-line pt-6 text-center">
          <p className="text-sm font-semibold text-muted">Add Credits with Key</p>
          <div className="mx-auto mt-3 flex max-w-md gap-2">
            <input
              placeholder="e.g., yc-hacks-25"
              className="h-11 flex-1 rounded-lg border border-line-strong bg-white px-3.5 text-sm placeholder:text-faint focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
            />
            <Button variant="soft" disabled>
              Submit
            </Button>
          </div>
        </div>
      </div>

      {creating && (
        <CreateKeyModal
          onClose={() => setCreating(false)}
          onCreated={(key) => {
            setCreating(false);
            setMinted(key);
            reload();
          }}
        />
      )}

      {minted && <MintedKeyModal minted={minted} onDone={() => setMinted(null)} />}

      {renaming && (
        <RenameKeyModal
          apiKey={renaming}
          onClose={() => setRenaming(null)}
          onRenamed={() => {
            setRenaming(null);
            reload();
          }}
        />
      )}

      {revoking && (
        <RevokeKeyModal
          apiKey={revoking}
          onClose={() => setRevoking(null)}
          onRevoked={() => {
            setRevoking(null);
            reload();
          }}
        />
      )}
    </div>
  );
}

function KeyRow({
  apiKey,
  onRename,
  onRevoke,
}: {
  apiKey: ApiKey;
  onRename: () => void;
  onRevoke: () => void;
}) {
  const { can } = useSession();

  const items = [
    ...(can("key:update")
      ? [
          {
            label: "Rename key",
            icon: <Pencil className="h-3.5 w-3.5" />,
            onSelect: onRename,
          },
        ]
      : []),
    ...(can("key:revoke")
      ? [
          {
            label: "Revoke key",
            icon: <Ban className="h-3.5 w-3.5" />,
            onSelect: onRevoke,
            danger: true,
          },
        ]
      : []),
  ];

  return (
    <tr className="border-t border-line first:border-t-0 hover:bg-canvas/50">
      <td className="px-4 py-4">
        <p className="font-bold text-ink">{apiKey.name}</p>
        <p className="font-mono text-xs text-faint">{apiKey.key_prefix}••••</p>
      </td>
      <td className="px-4 py-4">
        <Badge tone={ENV_TONE[apiKey.env]}>{apiKey.env}</Badge>
      </td>
      <td className="px-4 py-4">
        <div className="flex gap-1.5">
          {apiKey.scopes.map((scope) => (
            <Badge key={scope} tone="green">
              <Check className="h-3 w-3" /> {scope}
            </Badge>
          ))}
        </div>
      </td>
      <td className="px-4 py-4 text-muted">
        {apiKey.request_count.toLocaleString("en-US")}
      </td>
      <td className="px-4 py-4">
        {apiKey.last_used_at ? (
          <span className="text-xs text-muted">
            Last used {formatDate(apiKey.last_used_at)}
          </span>
        ) : (
          <div className="flex flex-col gap-1">
            <span className="h-0.5 w-24 rounded-full border-b border-dashed border-line-strong" />
            <span className="text-xs text-faint">Never used</span>
          </div>
        )}
      </td>
      <td className="px-4 py-4 text-ink">{formatDate(apiKey.created_at)}</td>
      <td className="px-4 py-4">
        <Menu
          label={`Actions for ${apiKey.name}`}
          trigger={<MoreHorizontal className="h-4 w-4" />}
          items={items}
        />
      </td>
    </tr>
  );
}

function CreateKeyModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (key: MintedKey) => void;
}) {
  const [name, setName] = useState("");
  const { env: currentEnv } = useEnv();
  const [env, setEnv] = useState<EnvironmentKind>(currentEnv);
  const [scopes, setScopes] = useState<KeyScope[]>(["query", "index"]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function toggle(scope: KeyScope) {
    setScopes((current) =>
      current.includes(scope)
        ? current.filter((s) => s !== scope)
        : [...current, scope],
    );
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(
        await keysApi.create({
          env,
          name: name.trim() || undefined,
          scopes,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create the key.");
      setBusy(false);
    }
  }

  return (
    <Modal
      title="Create API key"
      description="Name it and choose what it can do. A key can access everything it’s permissioned for."
      onClose={onClose}
    >
      <form onSubmit={submit} className="space-y-5">
        <div>
          <Label>Name</Label>
          <Input
            autoFocus
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. search-web"
          />
        </div>

        <div>
          <Label>Environment</Label>
          <Segmented options={ENVIRONMENTS} value={env} onChange={setEnv} />
        </div>

        <div>
          <Label>Permissions</Label>
          <div className="space-y-2">
            {SCOPES.map((scope) => (
              <ScopeToggle
                key={scope.value}
                title={scope.title}
                description={scope.description}
                checked={scopes.includes(scope.value)}
                onChange={() => toggle(scope.value)}
              />
            ))}
          </div>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}

        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy || scopes.length === 0}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Create key
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function ScopeToggle({
  title,
  description,
  checked,
  onChange,
}: {
  title: string;
  description: string;
  checked: boolean;
  onChange: () => void;
}) {
  return (
    <label
      className={
        checked
          ? "flex cursor-pointer items-start gap-3 rounded-lg border border-brand/40 bg-brand-soft/40 p-3.5"
          : "flex cursor-pointer items-start gap-3 rounded-lg border border-line p-3.5 hover:border-line-strong"
      }
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={onChange}
        className="mt-0.5 h-4 w-4 shrink-0 accent-brand cursor-pointer"
      />
      <span>
        <span className="block text-sm font-bold text-ink">{title}</span>
        <span className="block text-xs text-muted">{description}</span>
      </span>
    </label>
  );
}

function RenameKeyModal({
  apiKey,
  onClose,
  onRenamed,
}: {
  apiKey: ApiKey;
  onClose: () => void;
  onRenamed: () => void;
}) {
  const [name, setName] = useState(apiKey.name);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await keysApi.rename(apiKey.id, name.trim());
      onRenamed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not rename the key.");
      setBusy(false);
    }
  }

  return (
    <Modal
      title="Rename API key"
      description="Only the label changes. The key itself, and everything it can do, stays the same."
      onClose={onClose}
    >
      <form onSubmit={submit} className="space-y-5">
        <div>
          <Label>Name</Label>
          <Input
            autoFocus
            required
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <p className="mt-1.5 font-mono text-xs text-faint">
            {apiKey.key_prefix}••••
          </p>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}

        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy || !name.trim()}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Save name
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function RevokeKeyModal({
  apiKey,
  onClose,
  onRevoked,
}: {
  apiKey: ApiKey;
  onClose: () => void;
  onRevoked: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function revoke() {
    setBusy(true);
    setError(null);
    try {
      await keysApi.revoke(apiKey.id);
      onRevoked();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not revoke the key.");
      setBusy(false);
    }
  }

  return (
    <Modal
      title={`Revoke ${apiKey.name}?`}
      description="This takes effect immediately and cannot be undone. Anything still presenting this key stops working."
      onClose={onClose}
    >
      <p className="font-mono text-xs text-faint">{apiKey.key_prefix}••••</p>

      {error && <p className="mt-3 text-sm text-danger">{error}</p>}

      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button variant="danger" disabled={busy} onClick={revoke}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Revoke key
        </Button>
      </div>
    </Modal>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return <th className="px-4 py-3 font-bold">{children}</th>;
}

function UsageRow({
  label,
  value,
  max,
  note,
}: {
  label: string;
  value: number;
  max: number;
  note: string;
}) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-sm font-semibold text-ink">{label}</span>
        <span className="text-sm font-bold text-ink">
          {value} / {max.toLocaleString("en-US")}
        </span>
      </div>
      <ProgressBar value={value} max={max} />
      <p className="mt-1.5 text-xs text-faint">{note}</p>
    </div>
  );
}

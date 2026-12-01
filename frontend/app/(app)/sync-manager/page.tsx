"use client";

import { useEffect, useState } from "react";
import {
  Cloud,
  Database,
  Droplet,
  FolderSync,
  Grid2x2,
  Loader2,
  Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useEnv } from "@/components/EnvProvider";
import { ApiError, collections as collectionsApi } from "@/lib/api";
import type { Collection } from "@/lib/types";
import {
  Badge,
  Button,
  Input,
  Label,
  PageTitle,
  Segmented,
  Select,
  Textarea,
} from "@/components/ui";
import { cn } from "@/lib/cn";

type ProviderId = "s3" | "gcs" | "r2" | "supabase" | "b2";

type Provider = {
  id: ProviderId;
  label: string;
  icon: LucideIcon;
  tone: string;
};

const PROVIDERS: readonly Provider[] = [
  { id: "s3", label: "Amazon S3", icon: Database, tone: "bg-amber-100 text-amber-700" },
  { id: "gcs", label: "Google Cloud Storage", icon: Grid2x2, tone: "bg-blue-100 text-blue-700" },
  { id: "r2", label: "Cloudflare R2", icon: Cloud, tone: "bg-orange-100 text-orange-700" },
  { id: "supabase", label: "Supabase Storage", icon: Zap, tone: "bg-emerald-100 text-emerald-700" },
  { id: "b2", label: "Backblaze B2", icon: Droplet, tone: "bg-red-100 text-red-700" },
];

const REGIONS = [
  "us-east-1",
  "us-east-2",
  "us-west-1",
  "us-west-2",
  "eu-west-1",
  "eu-west-2",
  "eu-central-1",
  "ap-southeast-1",
  "ap-southeast-2",
  "ap-northeast-1",
  "sa-east-1",
];

const PROCESSING_HINT =
  "AI-enhanced extraction for complex layouts, tables, figures and charts.";

const DELETION_HINT: Record<string, string> = {
  Mirror: "Files deleted in the bucket are also removed from the collection.",
  Archive: "Deleted files stay in the collection, marked archived, instead of being removed.",
  Ignore: "Deletions in the bucket are not reflected in the collection at all.",
};

const BOX_W = 320;
const BOX_H = 240;
const HUB = { x: BOX_W / 2, y: 170 };
const RADIUS = 110;

const ARC_ANGLES_DEG = [-80, -40, 0, 40, 80];

function arcPoint(angleDeg: number) {
  const rad = (angleDeg * Math.PI) / 180;
  return {
    x: Math.round(HUB.x + RADIUS * Math.sin(rad)),
    y: Math.round(HUB.y - RADIUS * Math.cos(rad)),
  };
}

function ConnectorDiagram() {
  const order: ProviderId[] = ["gcs", "s3", "supabase", "r2", "b2"];
  const positions = order.map((id, i) => ({ id, ...arcPoint(ARC_ANGLES_DEG[i]) }));
  const center = HUB;

  return (
    <div className="relative mx-auto" style={{ width: BOX_W, height: BOX_H }}>
      <svg className="absolute inset-0 h-full w-full" aria-hidden="true">
        {positions.map((p) => (
          <line
            key={p.id}
            x1={p.x}
            y1={p.y}
            x2={center.x}
            y2={center.y}
            stroke="var(--color-line-strong)"
            strokeWidth={1.5}
            strokeDasharray="4 4"
          />
        ))}
      </svg>

      {positions.map((p) => {
        const provider = PROVIDERS.find((x) => x.id === p.id)!;
        const Icon = provider.icon;
        return (
          <div
            key={p.id}
            className={cn(
              "absolute grid h-12 w-12 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-xl border border-line bg-white shadow-sm",
            )}
            style={{ left: p.x, top: p.y }}
            title={provider.label}
          >
            <span className={cn("grid h-8 w-8 place-items-center rounded-lg", provider.tone)}>
              <Icon className="h-4 w-4" strokeWidth={1.75} />
            </span>
          </div>
        );
      })}

      <div
        className="absolute grid h-14 w-14 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-xl border border-line bg-white shadow-md"
        style={{ left: center.x, top: center.y }}
      >
        <FolderSync className="h-6 w-6 text-ink" strokeWidth={1.75} />
      </div>
    </div>
  );
}

export default function SyncManagerPage() {
  const { env } = useEnv();

  const [collections, setCollections] = useState<Collection[] | null>(null);
  const [collectionsError, setCollectionsError] = useState<string | null>(null);

  const [provider, setProvider] = useState<ProviderId>("s3");
  const [targetCollection, setTargetCollection] = useState("");
  const [bucket, setBucket] = useState("");
  const [region, setRegion] = useState(REGIONS[0]);
  const [auth, setAuth] = useState<"Assume role" | "Access key">("Access key");
  const [prefix, setPrefix] = useState("");
  const [processing, setProcessing] = useState<"Advanced" | "Basic">("Advanced");
  const [deletion, setDeletion] = useState<"Mirror" | "Archive" | "Ignore">("Mirror");
  const [cadence, setCadence] = useState("15");
  const [includePatterns, setIncludePatterns] = useState("");
  const [excludePatterns, setExcludePatterns] = useState("");

  const [listedEnv, setListedEnv] = useState(env);
  if (listedEnv !== env) {
    setListedEnv(env);
    setCollections(null);
  }

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await collectionsApi.list(env);
        if (cancelled) return;
        setCollections(list);
        setCollectionsError(null);
      } catch (err) {
        if (cancelled) return;
        setCollectionsError(
          err instanceof ApiError ? err.message : "Could not list collections.",
        );
        setCollections([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [env]);

  const activeProvider = PROVIDERS.find((p) => p.id === provider)!;

  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center justify-between border-b border-line px-8">
        <PageTitle>sync manager</PageTitle>
        <Badge tone="beta">BETA</Badge>
      </header>

      <div className="mx-auto grid max-w-6xl gap-10 px-8 py-6 lg:grid-cols-[320px_1fr]">
        <div className="hidden lg:sticky lg:top-24 lg:flex lg:justify-center lg:self-start">
          <ConnectorDiagram />
        </div>

        <div className="max-w-xl space-y-6">
          <div>
            <h2 className="font-display text-lg font-bold text-ink">
              Create your first sync
            </h2>
            <p className="mt-1 text-sm text-muted">
              Connect a cloud bucket to a collection. Marechal indexes it, then keeps
              it up to date.
            </p>
            <ul className="mt-3 space-y-1.5 text-xs text-muted">
              <li>
                <span className="font-semibold text-ink">Deletions are scoped to
                the sync.</span> Documents indexed through the API are never removed
                by it.
              </li>
              <li>
                <span className="font-semibold text-ink">Syncs combine.</span> A
                collection can have several syncs and direct API indexing at once.
              </li>
            </ul>
          </div>

          <div>
            <Label>Storage provider</Label>
            <div className="grid grid-cols-3 gap-2.5">
              {PROVIDERS.map((p) => {
                const Icon = p.icon;
                const active = p.id === provider;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setProvider(p.id)}
                    className={cn(
                      "flex flex-col items-center gap-2 rounded-lg border px-3 py-4 text-center text-xs font-semibold transition-colors cursor-pointer",
                      active
                        ? "border-brand bg-brand-soft/40 text-ink"
                        : "border-line-strong text-muted hover:border-line-strong hover:bg-panel",
                    )}
                  >
                    <span className={cn("grid h-8 w-8 place-items-center rounded-lg", p.tone)}>
                      <Icon className="h-4 w-4" strokeWidth={1.75} />
                    </span>
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <Label>Target collection</Label>
            {collectionsError && (
              <p className="mb-1.5 text-xs text-danger">{collectionsError}</p>
            )}
            <Select
              value={targetCollection}
              onChange={(e) => setTargetCollection(e.target.value)}
              disabled={collections === null}
            >
              <option value="">
                {collections === null ? "Loading collections…" : "Select a collection"}
              </option>
              {collections?.map((c) => (
                <option key={c.id} value={c.name}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>

          {provider === "supabase" && (
            <div>
              <Label>Endpoint URL</Label>
              <Input placeholder="https://<project>.supabase.co/storage/v1/s3" />
            </div>
          )}

          <div>
            <Label>Bucket</Label>
            <Input
              value={bucket}
              onChange={(e) => setBucket(e.target.value)}
              placeholder="my-bucket"
            />
          </div>

          {(provider === "s3" || provider === "supabase") && (
            <div>
              <Label>Region</Label>
              <Select value={region} onChange={(e) => setRegion(e.target.value)}>
                {REGIONS.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </Select>
            </div>
          )}

          {provider === "r2" && (
            <div>
              <Label>Account ID</Label>
              <Input placeholder="a1b2c3d4e5f6…" autoComplete="off" />
            </div>
          )}

          {provider === "gcs" ? (
            <div>
              <Label>Service account JSON</Label>
              <Textarea
                rows={4}
                placeholder='{"type":"service_account","project_id":"…"}'
                className="resize-none font-mono text-xs leading-5"
                autoComplete="off"
              />
            </div>
          ) : provider === "s3" ? (
            <div>
              <Label>Authentication</Label>
              <Segmented
                options={["Assume role", "Access key"] as const}
                value={auth}
                onChange={setAuth}
              />
              <div className="mt-4 space-y-4">
                {auth === "Assume role" ? (
                  <div>
                    <Label>Role ARN</Label>
                    <Input
                      placeholder="arn:aws:iam::123456789012:role/marechal-sync"
                      autoComplete="off"
                    />
                  </div>
                ) : (
                  <>
                    <div>
                      <Label>Access key ID</Label>
                      <Input placeholder="AKIAIOSFODNN7EXAMPLE" autoComplete="off" />
                    </div>
                    <div>
                      <Label>Secret access key</Label>
                      <Input type="password" autoComplete="new-password" />
                    </div>
                  </>
                )}
              </div>
            </div>
          ) : (
            <>
              <div>
                <Label>{provider === "b2" ? "Key ID" : "Access key ID"}</Label>
                <Input autoComplete="off" />
              </div>
              <div>
                <Label>{provider === "b2" ? "Application key" : "Secret access key"}</Label>
                <Input type="password" autoComplete="new-password" />
              </div>
            </>
          )}

          <div>
            <Label>Prefix (optional)</Label>
            <Input value={prefix} onChange={(e) => setPrefix(e.target.value)} placeholder="docs/" />
          </div>

          <div>
            <Label>Processing tier</Label>
            <Segmented
              options={["Advanced", "Basic"] as const}
              value={processing}
              onChange={setProcessing}
            />
            <p className="mt-1.5 text-xs text-faint">{PROCESSING_HINT}</p>
          </div>

          <div>
            <Label>Deletion policy</Label>
            <Segmented
              options={["Mirror", "Archive", "Ignore"] as const}
              value={deletion}
              onChange={setDeletion}
            />
            <p className="mt-1.5 text-xs text-faint">{DELETION_HINT[deletion]}</p>
          </div>

          <div>
            <Label>Sync cadence (minutes between checks)</Label>
            <Input
              type="number"
              min={5}
              value={cadence}
              onChange={(e) => setCadence(e.target.value)}
              placeholder="15"
            />
            <p className="mt-1.5 text-xs text-faint">
              Minimum 5 minutes. Leave blank for a manual sync (events + on-demand
              only).
            </p>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Include patterns</Label>
              <Textarea
                rows={2}
                value={includePatterns}
                onChange={(e) => setIncludePatterns(e.target.value)}
                placeholder="*.pdf, *.docx"
                className="resize-none text-xs"
              />
            </div>
            <div>
              <Label>Exclude patterns</Label>
              <Textarea
                rows={2}
                value={excludePatterns}
                onChange={(e) => setExcludePatterns(e.target.value)}
                placeholder="drafts/*"
                className="resize-none text-xs"
              />
            </div>
          </div>

          <Button disabled className="h-11">
            {collections === null && <Loader2 className="h-4 w-4 animate-spin" />}
            Create Sync ({activeProvider.label})
          </Button>
        </div>
      </div>
    </div>
  );
}

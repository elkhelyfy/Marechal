"use client";

import { useRef, useState } from "react";
import { AlertTriangle, Loader2, Plus, X } from "lucide-react";
import {
  MAX_UPLOAD_MB,
  PROCESSING_TYPE_HELP,
  runIngest,
  stageFiles,
  SUPPORTED_EXTENSIONS,
  type StagedFile,
} from "@/lib/ingest";
import { useActivity } from "@/components/ActivityProvider";
import { Badge, Button, Segmented } from "@/components/ui";
import type { EnvironmentKind, ProcessingType } from "@/lib/types";

const INDEXING_MODES: readonly {
  value: ProcessingType;
  label: string;
  title: string;
}[] = [
  { value: "basic", label: "Basic", title: PROCESSING_TYPE_HELP.basic },
  { value: "advanced", label: "Advanced", title: PROCESSING_TYPE_HELP.advanced },
];

export function AddDataPanel({
  env,
  collectionName,
  onIngested,
}: {
  env: EnvironmentKind;
  collectionName: string;
  onIngested: () => void;
}) {
  const { append, refresh, worker } = useActivity();
  const [staged, setStaged] = useState<StagedFile[]>([]);
  const [mode, setMode] = useState<ProcessingType>("advanced");
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const sendable = staged.filter((s) => s.problem === null);
  const skipped = staged.length - sendable.length;

  const noWorker = worker !== null && worker.reachable && !worker.alive;

  function addFiles(files: FileList | File[]) {
    setStaged((current) => [...current, ...stageFiles(files)]);
  }

  async function start() {
    if (sendable.length === 0 || busy) return;

    const batch = staged;
    setStaged([]);
    setBusy(true);

    await runIngest(env, collectionName, batch, append, mode);

    setBusy(false);
    refresh();
    onIngested();
  }

  return (
    <div className="space-y-3">
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
        }}
        className="rounded-xl border border-dashed border-line-strong bg-white/60 px-5 py-4 text-center"
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files?.length) addFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="mx-auto flex items-center gap-2 rounded-full bg-brand-soft px-3.5 py-1.5 text-sm font-semibold text-brand cursor-pointer hover:bg-brand/15"
        >
          <Plus className="h-4 w-4" />
          Upload files
        </button>
        <p className="mt-1.5 text-xs text-muted">or drag &amp; drop</p>
        <p className="mt-2 text-[11px] leading-relaxed text-faint">
          <span className="font-semibold">Supported:</span>{" "}
          {SUPPORTED_EXTENSIONS.join(", ")} · up to {MAX_UPLOAD_MB} MB each
        </p>
      </div>

      {noWorker && (
        <p className="flex items-start gap-2.5 rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-3 text-xs leading-relaxed text-amber-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            <span className="font-bold">No indexing worker is running.</span> Files will
            upload and be queued, but nothing will index them until one starts —{" "}
            <code className="rounded bg-white px-1 py-0.5 font-mono">make worker</code>{" "}
            in the back-end.
          </span>
        </p>
      )}

      {staged.length > 0 && (
        <div className="rounded-lg border border-line bg-white">
          <div className="flex items-center justify-between border-b border-line px-3.5 py-2.5">
            <span className="text-sm font-bold text-ink">
              {staged.length} file{staged.length === 1 ? "" : "s"} selected
            </span>
            <button
              type="button"
              onClick={() => setStaged([])}
              aria-label="Clear selected files"
              className="text-faint hover:text-danger cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <ul className="scroll-thin max-h-44 divide-y divide-line overflow-y-auto">
            {staged.map((s) => (
              <li key={s.key} className="flex items-center gap-3 px-3.5 py-2.5 text-sm">
                <Badge tone={s.problem === null ? "gray" : "purple"}>
                  {s.file.name.split(".").pop()?.toUpperCase() ?? "?"}
                </Badge>
                <span className="min-w-0 flex-1 truncate text-ink">{s.file.name}</span>
                {s.problem !== null && (
                  <span className="shrink-0 text-xs font-semibold text-danger">
                    {s.problem}
                  </span>
                )}
                <button
                  type="button"
                  onClick={() =>
                    setStaged((current) => current.filter((c) => c.key !== s.key))
                  }
                  aria-label={`Remove ${s.file.name}`}
                  className="text-faint hover:text-danger cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {sendable.length > 0 && (
        <div className="space-y-3">
          <Segmented<ProcessingType>
            size="md"
            className="w-full"
            options={INDEXING_MODES}
            value={mode}
            onChange={setMode}
          />
          <Button className="w-full" onClick={start} disabled={busy}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            {busy
              ? "Uploading…"
              : `Upload & index ${sendable.length} file${sendable.length === 1 ? "" : "s"} →`}
          </Button>
          {skipped > 0 && (
            <p className="text-center text-xs text-faint">
              {skipped} file{skipped === 1 ? "" : "s"} will be skipped.
            </p>
          )}
        </div>
      )}

      {staged.length > 0 && sendable.length === 0 && (
        <p className="flex items-start gap-2.5 rounded-lg border border-danger/30 bg-danger/5 px-3.5 py-3 text-xs leading-relaxed text-danger">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          None of the selected files can be ingested. Remove them and pick a supported
          type.
        </p>
      )}
    </div>
  );
}

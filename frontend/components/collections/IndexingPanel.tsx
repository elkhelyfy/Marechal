"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useActivity, type LogLevel } from "@/components/ActivityProvider";
import { PIPELINE_STAGE, STAGE_MAX, STATUS_LABEL } from "@/lib/ingest";
import { ProgressBar } from "@/components/ui";
import { cn } from "@/lib/cn";

const LEVEL_CLASS: Record<LogLevel, string> = {
  info: "text-muted",
  ok: "text-green-700",
  warn: "text-amber-700",
  error: "text-danger",
};

function stamp(at: number): string {
  return new Date(at).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(0);

  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(timer);
  }, [active]);

  return now;
}

function useRunStart(busy: boolean): number | null {
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const wasBusy = useRef(false);

  useEffect(() => {
    if (busy && !wasBusy.current) setStartedAt(Date.now());
    if (!busy && wasBusy.current) setStartedAt(null);
    wasBusy.current = busy;
  }, [busy]);

  return startedAt;
}

const LOG_HEIGHT = { initial: 176, min: 64 } as const;

const LOG_HEADROOM = 180;

export function IndexingPanel({ collectionName }: { collectionName: string }) {
  const {
    documents: everywhere,
    finished: finishedEverywhere,
    log,
    worker,
    error,
  } = useActivity();

  const [showLog, setShowLog] = useState(false);
  const [logHeight, setLogHeight] = useState<number>(LOG_HEIGHT.initial);
  const rootRef = useRef<HTMLDivElement>(null);
  const drag = useRef<{ y: number; height: number } | null>(null);

  const active = everywhere.filter((d) => d.collection_name === collectionName);
  const finished = finishedEverywhere.filter(
    (f) => f.collectionName === collectionName,
  );

  const busy = active.length > 0;
  const now = useNow(busy);
  const startedAt = useRunStart(busy);

  const done = finished.filter((f) => f.status === "done").length;
  const failed = finished.filter((f) => f.status === "failed").length;

  const inRun = active.length + finished.length;
  const reached =
    finished.length * STAGE_MAX +
    active.reduce((sum, d) => sum + PIPELINE_STAGE[d.status], 0);
  const percent =
    inRun === 0
      ? 0
      : !busy
        ? 100
        : Math.min(99, Math.round((reached / (STAGE_MAX * inRun)) * 100));

  const elapsed =
    startedAt === null || now === 0
      ? null
      : Math.max(0, Math.round((now - startedAt) / 1000));

  const stalled = worker !== null && worker.reachable && !worker.alive && busy;

  function startResize(event: React.PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    drag.current = { y: event.clientY, height: logHeight };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function onResize(event: React.PointerEvent<HTMLDivElement>) {
    const from = drag.current;
    if (from === null) return;
    const available = rootRef.current?.clientHeight ?? 0;
    const max = Math.max(LOG_HEIGHT.min, available - LOG_HEADROOM);
    const next = from.height - (event.clientY - from.y);
    setLogHeight(Math.min(max, Math.max(LOG_HEIGHT.min, next)));
  }

  function endResize(event: React.PointerEvent<HTMLDivElement>) {
    if (drag.current === null) return;
    drag.current = null;
    event.currentTarget.releasePointerCapture(event.pointerId);
  }

  return (
    <div
      ref={rootRef}
      className="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-white"
    >
      <div className="shrink-0 border-b border-line px-4 py-3">
        <div className="flex items-center gap-3">
          <h3 className="text-xs font-bold uppercase tracking-wide text-faint">
            Indexing
          </h3>

          <div className="ml-auto flex min-w-0 items-center gap-2">
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-brand" />
            ) : failed > 0 ? (
              <XCircle className="h-3.5 w-3.5 shrink-0 text-danger" />
            ) : inRun > 0 ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-green-600" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 shrink-0 text-faint" />
            )}
            <p className="min-w-0 truncate text-xs font-semibold text-ink">
              {busy
                ? `${done + failed} of ${inRun}`
                : inRun === 0
                  ? "Idle"
                  : failed > 0
                    ? `${done} indexed, ${failed} failed`
                    : `${done} indexed`}
            </p>
            {busy && (
              <p className="shrink-0 font-mono text-[11px] tabular-nums text-faint">
                {percent}%{elapsed === null ? "" : ` · ${elapsed}s`}
              </p>
            )}
          </div>
        </div>

        <div className="mt-2.5">
          <ProgressBar value={percent} />
        </div>
      </div>

    {stalled && (
        <div className="flex shrink-0 items-start gap-2.5 border-b border-danger/20 bg-danger/5 px-4 py-3">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
          <div className="min-w-0 text-xs leading-relaxed text-danger">
            <p className="font-bold">No indexing worker is running.</p>
            <p className="mt-0.5">
              {worker.queue_depth !== null && worker.queue_depth > 0
                ? `${worker.queue_depth} job${worker.queue_depth === 1 ? "" : "s"} are waiting and nothing is consuming them, so they will stay queued.`
                : "These documents are queued and nothing is consuming the queue, so they will stay that way."}{" "}
              Start one with{" "}
              <code className="rounded bg-white px-1 py-0.5 font-mono">make worker</code>{" "}
              in the back-end.
            </p>
          </div>
        </div>
      )}

      {error !== null && (
        <div className="flex shrink-0 items-start gap-2.5 border-b border-amber-200 bg-amber-50 px-4 py-3">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <p className="min-w-0 text-xs leading-relaxed text-amber-800">
            {error} Indexing may still be running — this is the check that failed, not
            the ingest.
          </p>
        </div>
      )}

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        {inRun === 0 ? (
          <div className="grid h-full place-items-center px-6 py-10 text-center">
            <p className="max-w-[16rem] text-sm text-muted">
              Each file moves through queue, parse, chunk, embed and index. The stage it
              is on shows here as it happens.
            </p>
          </div>
        ) : (
          <>
            {active.length > 0 && (
              <ul className="divide-y divide-line/70">
                {active.map((document) => (
                  <li key={document.id} className="px-4 py-2.5">
                    <div className="flex items-center gap-2.5">
                      <Loader2 className="h-3 w-3 shrink-0 animate-spin text-brand" />
                      <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink">
                        {document.filename}
                      </span>
                      <span className="shrink-0 text-[11px] font-semibold text-brand">
                        {STATUS_LABEL[document.status]}
                      </span>
                    </div>
                    <div className="mt-1.5 pl-[1.375rem]">
                      <ProgressBar
                        value={Math.round(
                          (PIPELINE_STAGE[document.status] / STAGE_MAX) * 100,
                        )}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}

            {finished.length > 0 && (
              <>
                <p className="border-t border-line bg-panel/60 px-4 py-2 text-[10px] font-bold uppercase tracking-wide text-faint">
                  Finished this session
                </p>
                <ul className="divide-y divide-line/70">
                  {finished.map((row) => (
                    <li key={`${row.id}-${row.at}`} className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        {row.status === "failed" ? (
                          <XCircle className="h-3 w-3 shrink-0 text-danger" />
                        ) : (
                          <CheckCircle2 className="h-3 w-3 shrink-0 text-green-600" />
                        )}
                        <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink">
                          {row.filename}
                        </span>
                        <span className="shrink-0 text-[11px] text-muted">
                          {row.status === "failed"
                            ? "Failed"
                            : row.pageCount === null
                              ? "Indexed"
                              : `${row.pageCount} pages`}
                        </span>
                      </div>
                      {row.errorReason !== null && (
                        <p className="mt-1 pl-[1.375rem] text-[11px] text-danger">
                          {row.errorReason}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
    </div>

    {log.length > 0 && (
      <div className="shrink-0">
        {showLog && (
          <div
            role="separator"
            aria-orientation="horizontal"
            aria-label="Resize the processing log"
            onPointerDown={startResize}
            onPointerMove={onResize}
            onPointerUp={endResize}
            onPointerCancel={endResize}
            className="group flex touch-none cursor-row-resize items-center justify-center border-t border-line py-1 hover:bg-panel"
          >
            <span className="h-0.5 w-8 rounded-full bg-line-strong group-hover:bg-brand" />
          </div>
        )}
        <button
          type="button"
          onClick={() => setShowLog((v) => !v)}
          className={cn(
            "flex w-full items-center gap-2 px-4 py-2 text-[10px] font-bold uppercase tracking-wide text-faint hover:text-brand cursor-pointer",
            !showLog && "border-t border-line",
          )}
        >
          {showLog ? (
            <ChevronDown className="h-3 w-3" />
          ) : (
            <ChevronUp className="h-3 w-3" />
          )}
          Processing log
          <span className="ml-auto font-mono text-[10px] normal-case tracking-normal">
            {log.length}
          </span>
        </button>
        {showLog && <LogView log={log} height={logHeight} />}
      </div>
    )}
    </div>
  );
}

function LogView({
  log,
  height,
}: {
  log: { id: number; at: number; text: string; level: LogLevel }[];
  height: number;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = ref.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [log, height]);

  return (
    <div
      ref={ref}
      style={{ height }}
      className="scroll-thin overflow-y-auto border-t border-line px-4 py-2 font-mono text-[11px] leading-relaxed"
    >
      {log.map((line) => (
        <p key={line.id} className={cn("break-words", LEVEL_CLASS[line.level])}>
          <span className="text-faint">{stamp(line.at)}</span> {line.text}
        </p>
      ))}
    </div>
  );
}

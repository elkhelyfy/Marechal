"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  X,
  XCircle,
} from "lucide-react";
import { useActivity, type LogLevel } from "@/components/ActivityProvider";
import { STATUS_LABEL } from "@/lib/ingest";
import { documentState } from "@/lib/document-state";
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

export function ActivityDock() {
  const { busy, documents, finished, log, worker, percent, startedAt, error, clear } =
    useActivity();

  const pathname = usePathname();
  const [expanded, setExpanded] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const now = useNow(busy);

  const wasBusy = useRef(false);
  useEffect(() => {
    if (busy && !wasBusy.current) setDismissed(false);
    wasBusy.current = busy;
  }, [busy]);

  if (pathname !== null && /^\/collections\/[^/]+/.test(pathname)) return null;

  if (log.length === 0 && !busy) return null;
  if (dismissed && !busy) return null;

  const outcomes = finished.map((f) =>
    documentState({ status: f.status, error_reason: f.errorReason }),
  );
  const done = outcomes.filter((state) => state === "ok").length;
  const partial = outcomes.filter((state) => state === "partial").length;
  const failed = outcomes.filter((state) => state === "failed").length;
  const total = documents.length + finished.length;
  const elapsed =
    startedAt === null || now === 0
      ? null
      : Math.max(0, Math.round((now - startedAt) / 1000));

  const stalled = worker !== null && worker.reachable && !worker.alive && busy;

  return (
    <div
      className={cn(
        "animate-in fixed bottom-6 right-24 z-40 flex w-[min(30rem,calc(100vw-9rem))] flex-col",
        "overflow-hidden rounded-2xl border border-line bg-white shadow-2xl shadow-brand/10",
      )}
      role="status"
      aria-live="polite"
    >
      <div className="flex items-center gap-3 px-4 py-3">
        {busy ? (
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-brand" />
        ) : failed > 0 ? (
          <XCircle className="h-4 w-4 shrink-0 text-danger" />
        ) : partial > 0 ? (
          <AlertTriangle className="h-4 w-4 shrink-0 text-warn" />
        ) : (
          <CheckCircle2 className="h-4 w-4 shrink-0 text-green-600" />
        )}

        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-bold text-ink">
            {busy
              ? `Indexing ${done + partial + failed} of ${total}`
              : [
                  done > 0 || (partial === 0 && failed === 0)
                    ? `${done} indexed`
                    : null,
                  partial > 0 ? `${partial} with gaps` : null,
                  failed > 0 ? `${failed} failed` : null,
                ]
                  .filter((part) => part !== null)
                  .join(", ")}
          </p>
          <p className="truncate text-[11px] text-faint">
            {busy
              ? `${percent}%${elapsed === null ? "" : ` · ${elapsed}s elapsed`}`
              : "Finished"}
          </p>
        </div>

        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-label={expanded ? "Collapse details" : "Expand details"}
          className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-muted hover:bg-panel cursor-pointer"
        >
          {expanded ? (
            <ChevronDown className="h-4 w-4" />
          ) : (
            <ChevronUp className="h-4 w-4" />
          )}
        </button>

        {!busy && (
          <button
            type="button"
            onClick={() => {
              setDismissed(true);
              clear();
            }}
            aria-label="Dismiss"
            className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-muted hover:bg-panel cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {busy && (
        <div className="px-4 pb-3">
          <ProgressBar value={percent} />
        </div>
      )}

      {stalled && (
        <div className="flex items-start gap-2.5 border-t border-danger/20 bg-danger/5 px-4 py-3">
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
        <div className="flex items-start gap-2.5 border-t border-amber-200 bg-amber-50 px-4 py-3">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <p className="min-w-0 text-xs leading-relaxed text-amber-800">
            {error} Indexing may still be running — this is the check that failed, not
            the ingest.
          </p>
        </div>
      )}

      {expanded && (
        <div className="border-t border-line">
          {documents.length > 0 && (
            <ul className="divide-y divide-line/70">
              {documents.map((document) => (
                <li key={document.id} className="flex items-center gap-3 px-4 py-2.5">
                  <Loader2 className="h-3 w-3 shrink-0 animate-spin text-brand" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-semibold text-ink">
                      {document.filename}
                    </span>
                    <Link
                      href={`/collections/${document.collection_name}`}
                      className="block truncate font-mono text-[10px] text-faint hover:text-brand hover:underline"
                    >
                      {document.collection_name}
                    </Link>
                  </span>
                  <span className="shrink-0 text-[11px] text-muted">
                    {STATUS_LABEL[document.status]}
                  </span>
                </li>
              ))}
            </ul>
          )}

          <LogView log={log} />
        </div>
      )}
    </div>
  );
}

function LogView({
  log,
}: {
  log: { id: number; at: number; text: string; level: LogLevel }[];
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = ref.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [log]);

  return (
    <div className="border-t border-line">
      <p className="px-4 py-2 text-[10px] font-bold uppercase tracking-wide text-faint">
        Processing log
      </p>
      <div
        ref={ref}
        className="scroll-thin max-h-44 overflow-y-auto px-4 pb-3 font-mono text-[11px] leading-relaxed"
      >
        {log.map((line) => (
          <p key={line.id} className={cn("break-words", LEVEL_CLASS[line.level])}>
            <span className="text-faint">{stamp(line.at)}</span> {line.text}
          </p>
        ))}
      </div>
    </div>
  );
}

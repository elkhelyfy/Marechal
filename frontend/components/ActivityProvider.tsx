"use client";

import {
  createContext,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, documents as documentsApi, ingest as ingestApi } from "@/lib/api";
import { useEnv } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { PIPELINE_STAGE, STAGE_MAX } from "@/lib/ingest";
import { documentState } from "@/lib/document-state";
import type {
  ActiveDocument,
  DocumentStatus,
  EnvironmentKind,
  IngestActivity,
  WorkerStatus,
} from "@/lib/types";

const BUSY_MS = 4_000;

const IDLE_MS = 30_000;

const HIDDEN_MS = 60_000;

const RECONNECT_MIN_MS = 1_000;
const RECONNECT_MAX_MS = 30_000;

const MAX_LOG = 400;

const MAX_FINISHED = 50;

export type LogLevel = "info" | "ok" | "warn" | "error";

export interface LogLine {
  id: number;
  at: number;
  text: string;
  level: LogLevel;
}

export interface FinishedDocument {
  id: string;
  collectionName: string;
  filename: string;
  status: DocumentStatus;
  errorReason: string | null;
  pageCount: number | null;
  at: number;
}

interface ActivityValue {
  documents: ActiveDocument[];
  worker: WorkerStatus | null;
  busy: boolean;
  finished: FinishedDocument[];
  log: LogLine[];
  startedAt: number | null;
  percent: number;
  error: string | null;
  activeByCollection: Map<string, number>;
  signature: string;
  append: (text: string, level?: LogLevel) => void;
  refresh: () => void;
  clear: () => void;
}

const ActivityContext = createContext<ActivityValue | null>(null);

interface Snapshot {
  env: EnvironmentKind;
  documents: ActiveDocument[];
  worker: WorkerStatus | null;
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

export function ActivityProvider({ children }: { children: React.ReactNode }) {
  const { env } = useEnv();
  const { can, status: sessionStatus } = useSession();
  const enabled = sessionStatus === "authenticated" && can("document:read");

  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [log, setLog] = useState<LogLine[]>([]);
  const [finished, setFinished] = useState<FinishedDocument[]>([]);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const seenRef = useRef<Map<string, ActiveDocument>>(new Map());
  const firstTickRef = useRef(true);
  const workerWarnedRef = useRef(false);
  const lineIdRef = useRef(0);

  const wakeRef = useRef<(() => void) | null>(null);

  const append = useCallback((text: string, level: LogLevel = "info") => {
    setLog((current) => {
      const next = [
        ...current,
        { id: (lineIdRef.current += 1), at: Date.now(), text, level },
      ];
      return next.length > MAX_LOG ? next.slice(next.length - MAX_LOG) : next;
    });
  }, []);

  const resolveOutcome = useCallback(
    async (gone: ActiveDocument) => {
      try {
        const row = await documentsApi.get(env, gone.collection_name, gone.id);
        setFinished((current) =>
          [
            {
              id: row.id,
              collectionName: gone.collection_name,
              filename: row.filename,
              status: row.status,
              errorReason: row.error_reason,
              pageCount: row.page_count,
              at: Date.now(),
            },
            ...current.filter((f) => f.id !== row.id),
          ].slice(0, MAX_FINISHED),
        );

        const state = documentState(row);
        if (state === "ok") {
          const pages =
            row.page_count === null ? "" : ` — ${plural(row.page_count, "page")}`;
          append(`${row.filename} indexed and searchable${pages}`, "ok");
        } else if (state === "partial") {
          append(
            `${row.filename} indexed with gaps — ${row.error_reason ?? "some pages could not be read"}`,
            "warn",
          );
        } else if (state === "failed") {
          append(
            `${row.filename} failed — ${row.error_reason ?? "no reason given"}`,
            "error",
          );
        } else {
          append(`${row.filename} is now ${row.status}`, "warn");
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          append(`${gone.filename} was deleted before indexing finished`, "warn");
          return;
        }
        append(
          `${gone.filename} left the queue, but its outcome could not be read`,
          "warn",
        );
      }
    },
    [env, append],
  );

  const absorb = useCallback(
    (activity: IngestActivity) => {
      const previous = seenRef.current;
      const current = new Map(activity.documents.map((d) => [d.id, d]));

      if (firstTickRef.current) {
        firstTickRef.current = false;
        if (activity.documents.length > 0) {
          append(
            `Resumed: ${plural(activity.documents.length, "document")} already being indexed`,
          );
        }
      } else {
        for (const document of activity.documents) {
          const before = previous.get(document.id);
          if (before === undefined || before.status !== document.status) {
            append(`${document.filename} → ${document.status}`);
          }
        }
      }

      for (const [id, gone] of previous) {
        if (!current.has(id)) void resolveOutcome(gone);
      }

      const wasBusy = previous.size > 0;
      const isBusy = current.size > 0;
      if (isBusy && !wasBusy) setStartedAt(Date.now());
      if (!isBusy && wasBusy) setStartedAt(null);

      const stalled =
        activity.worker.reachable && !activity.worker.alive && isBusy;
      if (stalled && !workerWarnedRef.current) {
        workerWarnedRef.current = true;
        append(
          "No indexing worker is running — queued documents will not progress until one starts",
          "error",
        );
      } else if (!stalled && workerWarnedRef.current) {
        workerWarnedRef.current = false;
        if (activity.worker.alive) append("An indexing worker is available again", "ok");
      }

      seenRef.current = current;
      setSnapshot({ env, documents: activity.documents, worker: activity.worker });
      setError(null);
    },
    [env, append, resolveOutcome],
  );

  useEffect(() => {
    if (!enabled) return;

    seenRef.current = new Map();
    firstTickRef.current = true;
    workerWarnedRef.current = false;

    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const schedule = (ms: number) => {
      if (!cancelled) timer = setTimeout(() => void tick(), ms);
    };

    async function tick(): Promise<void> {
      if (cancelled) return;
      if (document.hidden) {
        schedule(HIDDEN_MS);
        return;
      }
      try {
        const activity = await ingestApi.activity(env);
        if (cancelled) return;
        absorb(activity);
        schedule(activity.documents.length > 0 ? BUSY_MS : IDLE_MS);
        return;
      } catch (err) {
        if (cancelled) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Could not reach the API to check indexing progress.",
        );
      }
      schedule(seenRef.current.size > 0 ? BUSY_MS : IDLE_MS);
    }

    const wake = () => {
      clearTimeout(timer);
      void tick();
    };
    wakeRef.current = wake;

    void tick();

    const onVisibility = () => {
      if (!document.hidden) wake();
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      wakeRef.current = null;
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled, env, absorb]);

  useEffect(() => {
    if (!enabled) return;

    const controller = new AbortController();
    let cancelled = false;
    let delay = RECONNECT_MIN_MS;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const run = async () => {
      while (!cancelled) {
        try {
          await ingestApi.events(
            env,
            (name) => {
              if (name === "ready") {
                delay = RECONNECT_MIN_MS;
                return;
              }
              wakeRef.current?.();
            },
            controller.signal,
          );
          if (cancelled) return;
        } catch {
          if (cancelled) return;
        }

        await new Promise<void>((resolve) => {
          timer = setTimeout(resolve, delay);
        });
        delay = Math.min(delay * 2, RECONNECT_MAX_MS);
        if (!cancelled) wakeRef.current?.();
      }
    };

    void run();

    return () => {
      cancelled = true;
      clearTimeout(timer);
      controller.abort();
    };
  }, [enabled, env]);

  const refresh = useCallback(() => {
    wakeRef.current?.();
  }, []);

  const clear = useCallback(() => {
    setLog([]);
    setFinished([]);
  }, []);

  const live = snapshot?.env === env ? snapshot : null;

  const value = useMemo<ActivityValue>(() => {
    const documents = live?.documents ?? [];
    const activeByCollection = new Map<string, number>();
    for (const document of documents) {
      activeByCollection.set(
        document.collection_name,
        (activeByCollection.get(document.collection_name) ?? 0) + 1,
      );
    }

    const inRun = documents.length + finished.length;
    const reached =
      finished.length * STAGE_MAX +
      documents.reduce((sum, d) => sum + PIPELINE_STAGE[d.status], 0);

    return {
      documents,
      worker: live?.worker ?? null,
      busy: documents.length > 0,
      finished,
      log,
      startedAt,
      percent:
        inRun === 0
          ? 0
          : documents.length === 0
            ? 100
            : Math.min(99, Math.round((reached / (STAGE_MAX * inRun)) * 100)),
      error,
      activeByCollection,
      signature: documents.map((d) => `${d.id}:${d.status}`).join("|"),
      append,
      refresh,
      clear,
    };
  }, [live, finished, log, startedAt, error, append, refresh, clear]);

  return <ActivityContext value={value}>{children}</ActivityContext>;
}

export function useActivity(): ActivityValue {
  const value = use(ActivityContext);
  if (!value) {
    throw new Error("useActivity must be used inside <ActivityProvider>");
  }
  return value;
}

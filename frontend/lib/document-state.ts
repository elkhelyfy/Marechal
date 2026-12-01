import type { DocumentStatus } from "@/lib/types";

export type DocumentState = "in-flight" | "ok" | "partial" | "failed";

export interface StatefulDocument {
  status: DocumentStatus;
  error_reason: string | null;
}

const IN_FLIGHT: ReadonlySet<DocumentStatus> = new Set<DocumentStatus>([
  "pending",
  "queued",
  "parsing",
  "chunking",
  "embedding",
  "indexing",
]);

export function isInFlight(status: DocumentStatus): boolean {
  return IN_FLIGHT.has(status);
}

export function documentState(row: StatefulDocument): DocumentState {
  if (row.status === "failed") return "failed";
  if (IN_FLIGHT.has(row.status)) return "in-flight";
  if (row.error_reason !== null && row.error_reason !== "") return "partial";
  return "ok";
}

export function stateLabel(row: StatefulDocument): string {
  return documentState(row) === "partial" ? "partial" : row.status;
}

export const STATE_TONE: Record<DocumentState, "green" | "cyan" | "purple" | "amber"> =
  {
    "in-flight": "cyan",
    ok: "green",
    partial: "amber",
    failed: "purple",
  };

export function reasonTone(row: StatefulDocument): "danger" | "warn" {
  return documentState(row) === "partial" ? "warn" : "danger";
}

import { getRuntimeEnv } from "./runtime-env";
import { ApiError, documents as documentsApi } from "./api";
import type {
  CollectionDocument,
  DocumentStatus,
  EnvironmentKind,
  ProcessingType,
} from "./types";

export const DEFAULT_PROCESSING_TYPE: ProcessingType = "advanced";

export const PROCESSING_TYPE_HELP: Record<ProcessingType, string> = {
  basic: "Text extraction only — unreadable pages are skipped, images not described",
  advanced: "OCR reads scanned pages + vision captions figures — slower, most complete",
};

export const SUPPORTED_EXTENSIONS = [
  "pdf", "docx", "pptx", "xlsx", "csv", "txt", "md", "html", "htm",
  "png", "jpg", "jpeg", "webp", "gif",
] as const;

export const MAX_UPLOAD_MB = getRuntimeEnv().maxUploadMb;

const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

export const PIPELINE_STAGE: Record<DocumentStatus, number> = {
  pending: 1,
  queued: 2,
  parsing: 3,
  chunking: 4,
  embedding: 5,
  indexing: 6,
  done: 7,
  failed: 7,
};

export const STAGE_MAX = 7;

export const STATUS_LABEL: Record<DocumentStatus, string> = {
  pending: "Waiting to be queued",
  queued: "Queued",
  parsing: "Extracting text",
  chunking: "Splitting into chunks",
  embedding: "Embedding",
  indexing: "Writing to the index",
  done: "Indexed",
  failed: "Failed",
};

export type LogLevel = "info" | "ok" | "warn" | "error";

export function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot === -1 ? "" : filename.slice(dot + 1).toLowerCase();
}

export function isSupported(filename: string): boolean {
  return (SUPPORTED_EXTENSIONS as readonly string[]).includes(
    extensionOf(filename),
  );
}

export interface StagedFile {
  key: string;
  file: File;
  problem: string | null;
}

export interface IngestOutcome {
  queued: CollectionDocument[];
  rejected: number;
}

let stagedCounter = 0;

export function stageFiles(files: FileList | File[]): StagedFile[] {
  return Array.from(files).map((file) => ({
    key: `staged-${(stagedCounter += 1)}`,
    file,
    problem: describeProblem(file),
  }));
}

function describeProblem(file: File): string | null {
  if (!isSupported(file.name)) {
    const ext = extensionOf(file.name);
    return ext ? `.${ext} cannot be parsed` : "no file extension";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `over the ${MAX_UPLOAD_MB} MB limit`;
  }
  if (file.size === 0) {
    return "the file is empty";
  }
  return null;
}

function reason(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "unknown error";
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

export async function runIngest(
  env: EnvironmentKind,
  collectionName: string,
  staged: StagedFile[],
  log: (text: string, level?: LogLevel) => void,
  processingType: ProcessingType = DEFAULT_PROCESSING_TYPE,
): Promise<IngestOutcome> {
  const sendable = staged.filter((s) => s.problem === null);
  const unsendable = staged.filter((s) => s.problem !== null);
  const uploaded: CollectionDocument[] = [];
  let rejected = unsendable.length;

  log(`Uploading ${plural(sendable.length, "file")} to ${collectionName} (${env})`);
  for (const skipped of unsendable) {
    log(`Skipped ${skipped.file.name}: ${skipped.problem}`, "warn");
  }

  for (const item of sendable) {
    try {
      const { document, created } = await documentsApi.upload(env, collectionName, {
        file: item.file,
        processingType,
      });
      uploaded.push(document);
      log(
        created
          ? `Uploaded ${document.filename} (${document.content_hash.slice(0, 12)})`
          : `${document.filename} was already uploaded — reusing it`,
      );
    } catch (error) {
      rejected += 1;
      log(`Could not upload ${item.file.name}: ${reason(error)}`, "error");
    }
  }

  if (uploaded.length === 0) {
    log("Nothing was uploaded.", "error");
    return { queued: [], rejected };
  }

  const queued: CollectionDocument[] = [];
  for (const document of uploaded) {
    try {
      const accepted = await documentsApi.index(
        env,
        collectionName,
        document.id,
        document.status === "done",
      );
      queued.push(accepted);
      log(`Queued ${accepted.filename}`);
    } catch (error) {
      if (error instanceof ApiError && error.code === "index_in_flight") {
        queued.push(document);
        log(`${document.filename} is already being indexed — following it`);
        continue;
      }
      rejected += 1;
      log(`Could not queue ${document.filename}: ${reason(error)}`, "error");
    }
  }

  log(
    queued.length === 0
      ? "Nothing reached the queue."
      : `${plural(queued.length, "document")} on the queue.`,
    queued.length === 0 ? "error" : "info",
  );

  return { queued, rejected };
}

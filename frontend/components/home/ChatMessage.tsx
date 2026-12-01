"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { FileText, FolderOpen, ImageIcon, Loader2, Table } from "lucide-react";
import { Badge } from "@/components/ui";
import { chunks as chunksApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useEnv } from "@/components/EnvProvider";
import type { QuerySource } from "@/lib/types";

export type ChatMessage =
  | { id: string; role: "user"; text: string }
  | {
      id: string;
      role: "assistant";
      collectionName: string;
      status: "searching" | "answering" | "done" | "error";
      text: string;
      sources: QuerySource[];
      refused: boolean;
      error?: string;
    };

const MARKDOWN_COMPONENTS = {
  p: (props: React.ComponentProps<"p">) => <p className="mb-3 last:mb-0" {...props} />,
  ul: (props: React.ComponentProps<"ul">) => (
    <ul className="mb-3 list-disc space-y-1 pl-5 last:mb-0" {...props} />
  ),
  ol: (props: React.ComponentProps<"ol">) => (
    <ol className="mb-3 list-decimal space-y-1 pl-5 last:mb-0" {...props} />
  ),
  strong: (props: React.ComponentProps<"strong">) => (
    <strong className="font-bold text-ink" {...props} />
  ),
  blockquote: (props: React.ComponentProps<"blockquote">) => (
    <blockquote
      className="mb-3 border-l-2 border-line-strong pl-3 italic text-muted last:mb-0"
      {...props}
    />
  ),
  code: (props: React.ComponentProps<"code">) => (
    <code className="rounded-sm bg-panel px-1 py-0.5 font-mono text-[0.85em]" {...props} />
  ),
  a: (props: React.ComponentProps<"a">) => (
    <a
      className="text-brand underline hover:no-underline"
      target="_blank"
      rel="noreferrer"
      {...props}
    />
  ),
};

function sourceLabel(source: QuerySource): string {
  return source.page_number != null
    ? `${source.filename}, p. ${source.page_number}`
    : source.filename;
}

const TYPE_ICON = {
  image_caption: ImageIcon,
  visual: ImageIcon,
  table: Table,
  text: FileText,
} as const;

function SourceImage({ source }: { source: QuerySource }) {
  const { env } = useEnv();
  const [fetchedUrl, setFetchedUrl] = useState<string | null>(null);
  const [broken, setBroken] = useState(false);
  const url = source.image_url ?? fetchedUrl;

  useEffect(() => {
    if (source.image_url) return;
    let cancelled = false;
    void (async () => {
      try {
        const fresh = await chunksApi.imageUrl(env, source.chunk_id);
        if (!cancelled) setFetchedUrl(fresh);
      } catch {
        if (!cancelled) setBroken(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [env, source.chunk_id, source.image_url]);

  if (!url || broken) return null;
  return (
    <figure className="min-w-0">
      <img
        src={url}
        alt={source.text.slice(0, 120) || source.filename}
        onError={() => setBroken(true)}
        className="max-h-56 w-auto rounded-lg border border-line bg-white object-contain"
      />
      <figcaption className="mt-1 truncate font-mono text-[11px] text-faint">
        {sourceLabel(source)}
      </figcaption>
    </figure>
  );
}

export function ChatMessageView({ message }: { message: ChatMessage }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-2xl bg-panel px-4 py-2 text-sm text-ink">
          {message.text}
        </div>
      </div>
    );
  }

  const finished = message.status === "done" && !message.refused;

  const cited = message.sources.filter((s) => s.cited);
  const pictures = cited
    .filter((s) => s.chunk_type === "image_caption" || s.chunk_type === "visual")
    .slice(0, 3);

  return (
    <div className="max-w-[85%] text-sm text-ink">
      {message.status === "searching" ? (
        <div className="flex items-center gap-2 text-muted">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          Searching <span className="font-semibold">{message.collectionName}</span>…
        </div>
      ) : (
        <>
          <div className="mb-2 flex items-center gap-1.5 text-xs text-faint">
            <FolderOpen className="h-3.5 w-3.5" />
            Searched <span className="font-semibold text-muted">{message.collectionName}</span>
          </div>

          {message.status === "error" ? (
            <p className="text-danger">{message.error}</p>
          ) : (
            <div className={cn(message.refused && "italic text-muted")}>
              <ReactMarkdown components={MARKDOWN_COMPONENTS}>
                {message.text || (message.status === "answering" ? "…" : "")}
              </ReactMarkdown>
            </div>
          )}

          {finished && pictures.length > 0 && (
            <div className="mt-3 flex flex-wrap items-start gap-3">
              {pictures.map((source) => (
                <SourceImage key={source.chunk_id} source={source} />
              ))}
            </div>
          )}

          {finished && cited.length > 0 && (
            <div className="mt-3">
              <div className="flex flex-wrap gap-1.5">
                {cited.slice(0, 6).map((source) => {
                  const Icon = TYPE_ICON[source.chunk_type] ?? FileText;
                  return (
                    <Badge key={source.chunk_id} tone="brand">
                      <span className="inline-flex items-center gap-1">
                        <Icon className="h-3 w-3" />
                        {sourceLabel(source)}
                      </span>
                    </Badge>
                  );
                })}
              </div>
              <p className="mt-1.5 text-[11px] text-faint">
                {cited.length} of {message.sources.length} retrieved{" "}
                {message.sources.length === 1 ? "passage" : "passages"} used in this answer
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}

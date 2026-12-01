import * as React from "react";
import { cn } from "@/lib/cn";
import { Badge } from "@/components/ui";
import type { BadgeTone } from "@/components/ui";
import { MethodTag, type HttpMethod } from "./Method";

export type Scope = "query" | "index" | "manage";

const SCOPE_TONE: Record<Scope, BadgeTone> = {
  query: "gray",
  index: "gray",
  manage: "purple",
};

export function Endpoint({
  id,
  method,
  path,
  scope,
  summary,
  children,
}: {
  id: string;
  method: HttpMethod;
  path: string;
  scope: Scope;
  summary: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <section id={id} className="scroll-mt-20 border-t border-line py-8 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2.5">
        <MethodTag method={method} />
        <code className="font-mono text-sm font-semibold text-ink">{path}</code>
        <Badge tone={SCOPE_TONE[scope]}>{scope}</Badge>
      </div>

      <div className="mt-3 text-sm leading-relaxed text-muted">{summary}</div>
      {children}
    </section>
  );
}

export function Detail({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="mt-5">
      <p className="text-[11px] font-bold uppercase tracking-wide text-faint">{title}</p>
      <div className="mt-2 text-sm leading-relaxed text-muted">{children}</div>
    </div>
  );
}

export function Params({
  rows,
  columns = ["Field", "Type"],
}: {
  rows: readonly { name: string; type: string; description: React.ReactNode }[];
  columns?: readonly [string, string];
}) {
  return (
    <div className="mt-2 overflow-x-auto scroll-thin">
      <table className="w-full min-w-[34rem] border-collapse text-left">
        <thead>
          <tr className="border-b border-line">
            {[columns[0], columns[1], ""].map((h, i) => (
              <th
                key={i}
                className="pb-2 pr-4 text-[11px] font-bold uppercase tracking-wide text-faint"
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name} className="border-b border-line last:border-0 align-top">
              <td className="py-2.5 pr-4 font-mono text-xs font-semibold text-ink">
                {row.name}
              </td>
              <td className="py-2.5 pr-4 font-mono text-xs text-faint">{row.type}</td>
              <td className="py-2.5 text-xs leading-relaxed text-muted">
                {row.description}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Note({
  tone = "info",
  children,
}: {
  tone?: "info" | "warn";
  children: React.ReactNode;
}) {
  return (
    <p
      className={cn(
        "mt-3 rounded-lg border px-3.5 py-2.5 text-xs leading-relaxed",
        tone === "warn"
          ? "border-purple-200 bg-purple-50 text-purple-900"
          : "border-line bg-panel text-muted",
      )}
    >
      {children}
    </p>
  );
}

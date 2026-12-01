"use client";

import { CopyButton } from "@/components/ui";

export function CodeBlock({
  code,
  label,
  language = "bash",
}: {
  code: string;
  label?: string;
  language?: "bash" | "json" | "http";
}) {
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-line bg-panel">
      <div className="flex items-center gap-2 border-b border-line px-4 py-2">
        <span className="text-[11px] font-bold uppercase tracking-wide text-faint">
          {label ?? language}
        </span>
        <span className="ml-auto">
          <CopyButton value={code} label="Copy snippet" withText />
        </span>
      </div>
      <pre className="scroll-thin overflow-x-auto px-4 py-3 font-mono text-[11.5px] leading-relaxed text-ink">
        {code}
      </pre>
    </div>
  );
}

"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";

export function CopyButton({
  value,
  label,
  withText,
}: {
  value: string;
  label: string;
  withText?: boolean;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    await navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={label}
      title={label}
      className="flex shrink-0 items-center gap-1.5 text-xs font-semibold text-faint hover:text-brand cursor-pointer"
    >
      {copied ? (
        <>
          <Check className="h-3.5 w-3.5 text-brand" />
          {withText && "Copied"}
        </>
      ) : (
        <>
          <Copy className="h-3.5 w-3.5" />
          {withText && "Copy"}
        </>
      )}
    </button>
  );
}

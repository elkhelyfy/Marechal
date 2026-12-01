"use client";

import { Fragment } from "react";
import { cn } from "@/lib/cn";
import { Tooltip, TooltipContent, TooltipTrigger } from "./Tooltip";

const segmentSizes = {
  sm: "px-3.5 py-1.5 text-xs",
  md: "h-10 flex-1 px-4 text-sm",
} as const;

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  className,
  size = "sm",
}: {
  options: readonly T[] | readonly { value: T; label: string; title?: string }[];
  value: T;
  onChange: (v: T) => void;
  className?: string;
  size?: keyof typeof segmentSizes;
}) {
  const items = options.map((o) =>
    typeof o === "string" ? { value: o, label: o } : o,
  );

  return (
    <div
      className={cn(
        "inline-flex rounded-lg bg-panel p-0.5",
        size === "md" && "w-full",
        className,
      )}
    >
      {items.map((o) => {
        const active = o.value === value;
        const button = (
          <button
            type="button"
            onClick={() => onChange(o.value)}
            className={cn(
              "rounded-md font-semibold transition-all cursor-pointer",
              segmentSizes[size],
              active
                ? "bg-white text-brand shadow-sm"
                : "text-muted hover:text-ink",
            )}
          >
            {o.label}
          </button>
        );
        return o.title ? (
          <Tooltip key={o.value}>
            <TooltipTrigger asChild>{button}</TooltipTrigger>
            <TooltipContent>{o.title}</TooltipContent>
          </Tooltip>
        ) : (
          <Fragment key={o.value}>{button}</Fragment>
        );
      })}
    </div>
  );
}

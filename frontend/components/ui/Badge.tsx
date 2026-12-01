import * as React from "react";
import { cn } from "@/lib/cn";

export type BadgeTone =
  | "brand"
  | "cyan"
  | "gray"
  | "green"
  | "purple"
  | "beta"
  | "amber";

const badgeTones: Record<BadgeTone, string> = {
  brand: "bg-brand-soft text-brand",
  cyan: "bg-cyan-soft text-[#0369a1]",
  gray: "bg-panel text-muted",
  green: "bg-green-100 text-green-700",
  purple: "bg-purple-100 text-purple-700",
  beta: "bg-cyan-soft text-cyan",
  amber: "bg-amber-100 text-amber-800",
};

export function Badge({
  tone = "gray",
  className,
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-[11px] font-semibold leading-none",
        badgeTones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

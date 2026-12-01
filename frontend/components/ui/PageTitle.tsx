import * as React from "react";
import { cn } from "@/lib/cn";

export function PageTitle({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <h1
      className={cn(
        "display-tight font-display text-xl font-semibold text-ink",
        className,
      )}
    >
      {children}
    </h1>
  );
}

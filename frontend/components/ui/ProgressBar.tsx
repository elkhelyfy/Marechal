import { cn } from "@/lib/cn";

export function ProgressBar({
  value,
  max = 100,
  tone = "brand",
}: {
  value: number;
  max?: number;
  tone?: "brand" | "gray";
}) {
  const pct = Math.min(100, (value / max) * 100);
  return (
    <div className="h-2 w-full overflow-hidden rounded-sm bg-panel">
      <div
        className={cn(
          "h-full rounded-sm transition-all duration-500",
          tone === "brand"
            ? "bg-gradient-to-r from-cyan to-brand"
            : "bg-line-strong",
        )}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

import { cn } from "@/lib/cn";

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

const TONE: Record<HttpMethod, string> = {
  GET: "bg-cyan-soft text-[#0369a1]",
  PUT: "bg-purple-100 text-purple-700",
  POST: "bg-green-100 text-green-700",
  PATCH: "bg-brand-soft text-brand",
  DELETE: "bg-red-100 text-red-700",
};

export function MethodTag({
  method,
  size = "md",
}: {
  method: HttpMethod;
  size?: "sm" | "md";
}) {
  return (
    <span
      className={cn(
        "shrink-0 rounded-sm text-center font-mono font-bold leading-none",
        TONE[method],
        size === "sm"
          ? "w-[3.75rem] py-[5px] text-[10.5px] tracking-tight"
          : "px-2 py-1 text-[11px]",
      )}
    >
      {method}
    </span>
  );
}

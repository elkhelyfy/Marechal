"use client";

import { useSyncExternalStore } from "react";
import { cn } from "@/lib/cn";
import { CopyButton } from "@/components/ui";

export type Lang = "curl" | "python" | "typescript";

const LABEL: Record<Lang, string> = {
  curl: "cURL",
  python: "Python",
  typescript: "TypeScript",
};

const ORDER: readonly Lang[] = ["curl", "python", "typescript"];

const STORAGE_KEY = "marechal.docs.lang";

const listeners = new Set<() => void>();

function subscribe(onChange: () => void) {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

function isLang(value: string | null): value is Lang {
  return value === "curl" || value === "python" || value === "typescript";
}

function getSnapshot(): Lang {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return isLang(stored) ? stored : "curl";
}

function getServerSnapshot(): Lang {
  return "curl";
}

function setLang(next: Lang) {
  window.localStorage.setItem(STORAGE_KEY, next);
  for (const listener of listeners) listener();
}

export function CodeTabs({
  curl,
  python,
  typescript,
}: {
  curl: string;
  python?: string;
  typescript?: string;
}) {
  const selected = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  const available: Record<Lang, string | undefined> = { curl, python, typescript };
  const active: Lang = available[selected] !== undefined ? selected : "curl";
  const code = available[active] ?? curl;

  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-line bg-panel">
      <div className="flex items-center gap-1 border-b border-line px-2 py-1.5">
        {ORDER.filter((l) => available[l] !== undefined).map((l) => (
          <button
            key={l}
            type="button"
            onClick={() => setLang(l)}
            className={cn(
              "cursor-pointer rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors",
              l === active ? "bg-white text-brand shadow-sm" : "text-faint hover:text-ink",
            )}
          >
            {LABEL[l]}
          </button>
        ))}
        <span className="ml-auto pr-2">
          <CopyButton value={code} label={`Copy the ${LABEL[active]} snippet`} withText />
        </span>
      </div>
      <pre className="scroll-thin overflow-x-auto px-4 py-3 font-mono text-[11.5px] leading-relaxed text-ink">
        {code}
      </pre>
    </div>
  );
}

"use client";

import * as React from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check } from "lucide-react";
import { cn } from "@/lib/cn";

export interface MenuItem {
  label: string;
  icon?: React.ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  selected?: boolean;
  heading?: string;
}

const PANEL_WIDTH = 176;

export function Menu({
  trigger,
  label,
  items,
  className,
}: {
  trigger: React.ReactNode;
  label: string;
  items: MenuItem[];
  className?: string;
}) {
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  const open = at !== null;

  const place = useCallback(() => {
    const rect = button.current?.getBoundingClientRect();
    if (!rect) return;
    setAt({
      top: rect.bottom + 4,
      left: Math.max(8, rect.right - PANEL_WIDTH),
    });
  }, []);

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (button.current?.contains(target) || panel.current?.contains(target)) return;
      setAt(null);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setAt(null);
    };
    const onScroll = () => setAt(null);

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKey);
    document.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [open]);

  if (items.length === 0) return null;

  return (
    <div className={cn("relative", className)}>
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => (open ? setAt(null) : place())}
        className="grid h-8 w-8 place-items-center rounded-md text-faint transition-colors hover:bg-panel hover:text-ink cursor-pointer"
      >
        {trigger}
      </button>

      {at &&
        createPortal(
          <div
            ref={panel}
            role="menu"
            style={{ top: at.top, left: at.left, width: PANEL_WIDTH }}
            className="fixed z-50 overflow-hidden rounded-lg border border-line bg-white py-1 shadow-lg"
          >
            {items.map((item, i) => (
              <React.Fragment key={item.label}>
                {item.heading && (
                  <p
                    className={cn(
                      "px-3.5 pb-1 pt-2 text-[11px] font-bold uppercase tracking-wide text-faint",
                      i > 0 && "mt-1 border-t border-line pt-2.5",
                    )}
                  >
                    {item.heading}
                  </p>
                )}
                <button
                  role="menuitem"
                  type="button"
                  disabled={item.disabled || item.selected}
                  aria-current={item.selected ? "true" : undefined}
                  onClick={() => {
                    setAt(null);
                    item.onSelect();
                  }}
                  className={cn(
                    "flex w-full items-center gap-2.5 px-3.5 py-2 text-left text-sm font-semibold transition-colors cursor-pointer disabled:pointer-events-none",
                    item.selected
                      ? "text-green-700"
                      : item.danger
                        ? "text-danger hover:bg-danger/5 disabled:opacity-50"
                        : "text-ink hover:bg-panel disabled:opacity-50",
                  )}
                >
                  {item.selected ? (
                    <Check className="h-3.5 w-3.5 shrink-0" />
                  ) : (
                    item.icon
                  )}
                  {item.label}
                </button>
              </React.Fragment>
            ))}
          </div>,
          document.body,
        )}
    </div>
  );
}

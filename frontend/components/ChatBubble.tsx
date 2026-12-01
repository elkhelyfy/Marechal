"use client";

import { useState } from "react";
import { MessageCircle, X } from "lucide-react";

export function ChatBubble() {
  const [open, setOpen] = useState(false);

  return (
    <>
      {open && (
        <div className="animate-in fixed bottom-24 right-6 z-50 w-80 overflow-hidden rounded-2xl border border-line bg-white shadow-2xl shadow-brand/10">
          <div className="flex items-center justify-between bg-gradient-to-r from-cyan to-brand px-4 py-3 text-white">
            <span className="font-display font-semibold">Need a hand?</span>
            <button onClick={() => setOpen(false)} className="cursor-pointer opacity-90 hover:opacity-100">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="space-y-3 p-4">
            <p className="text-sm text-muted">
              Hey 👋 Ask us anything about indexing, search quality, or
              integrations.
            </p>
            <input
              placeholder="Type a message…"
              className="h-10 w-full rounded-lg border border-line-strong px-3 text-sm focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/20"
            />
          </div>
        </div>
      )}

      <button
        onClick={() => setOpen((v) => !v)}
        aria-label="Support chat"
        className="pulse-ring fixed bottom-6 right-6 z-50 grid h-13 w-13 place-items-center rounded-lg bg-brand p-3.5 text-white shadow-lg shadow-brand/40 transition-transform hover:scale-105 cursor-pointer"
      >
        {open ? <X className="h-5 w-5" /> : <MessageCircle className="h-5 w-5" />}
      </button>
    </>
  );
}

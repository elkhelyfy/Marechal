"use client";

import { AlertTriangle } from "lucide-react";
import { Button, CopyButton, Modal } from "@/components/ui";
import type { MintedKey } from "@/lib/types";

export function MintedKeyModal({
  minted,
  onDone,
}: {
  minted: MintedKey;
  onDone: () => void;
}) {
  return (
    <Modal
      title="New API key created"
      description="Copy it now. For security, it won’t be shown again."
      dismissible={false}
      onClose={onDone}
    >
      <div className="flex items-center gap-2 rounded-lg border border-line bg-canvas/60 p-3.5">
        <code className="min-w-0 flex-1 break-all font-mono text-xs text-ink">
          {minted.api_key}
        </code>
        <CopyButton value={minted.api_key} label="Copy API key" withText />
      </div>

      <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-brand/20 bg-brand-soft/40 px-3.5 py-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
        <p className="text-sm text-ink">
          Store it like a password. Anyone with this key can access your data.
        </p>
      </div>

      <div className="mt-5 flex justify-end">
        <Button onClick={onDone}>Done</Button>
      </div>
    </Modal>
  );
}

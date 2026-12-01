"use client";

import { LineChart } from "lucide-react";
import { PageTitle, Badge, EmptyState } from "@/components/ui";

export default function UsageAnalyticsPage() {
  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center justify-between border-b border-line px-8">
        <PageTitle>usage &amp; analytics</PageTitle>
        <Badge tone="beta">BETA</Badge>
      </header>

      <div className="mx-auto max-w-6xl px-8 py-6">
        <p className="text-sm text-muted">
          Indexing volume, query traffic and latency, broken down by collection and
          environment.
        </p>

        <div className="mt-6 rounded-xl border border-line bg-canvas/40 p-2">
          <EmptyState
            icon={<LineChart className="h-10 w-10" strokeWidth={1.5} />}
            title="No usage yet"
            description="Metrics will appear here once documents are indexed and queries start coming in"
          />
        </div>
      </div>
    </div>
  );
}

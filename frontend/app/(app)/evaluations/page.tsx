"use client";

import { useState } from "react";
import { BarChart3, KeyRound, Plus } from "lucide-react";
import { PageTitle, Button, EmptyState } from "@/components/ui";
import { Tabs } from "@/components/Tabs";

const TABS = [
  { id: "evals", label: "Evals" },
  { id: "qi", label: "Query Intelligence" },
];

export default function EvaluationsPage() {
  const [tab, setTab] = useState("evals");

  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center border-b border-line px-8">
        <PageTitle>evaluation suite</PageTitle>
      </header>

      <div className="mx-auto max-w-6xl px-8 py-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="text-sm text-muted">
            Empirically evaluate search quality across your collections
          </p>
          <div className="flex gap-3">
            <Button variant="outline">
              <KeyRound className="h-4 w-4" />
              Credentials
            </Button>
            <Button>
              <Plus className="h-4 w-4" />
              New Evaluation
            </Button>
          </div>
        </div>

        <div className="mt-6">
          <Tabs tabs={TABS} value={tab} onChange={setTab} />
        </div>

        <div className="mt-6 rounded-xl border border-line bg-canvas/40 p-2">
          <EmptyState
            icon={<BarChart3 className="h-10 w-10" strokeWidth={1.5} />}
            title="No evaluations yet"
            description="Create your first evaluation to measure search quality"
            action={
              <Button>
                <Plus className="h-4 w-4" />
                Create Evaluation
              </Button>
            }
          />
        </div>
      </div>
    </div>
  );
}

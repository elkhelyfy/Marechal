"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { ApiError, auth } from "@/lib/api";
import { readSession } from "@/lib/session";
import { Button, Input, Label } from "@/components/ui";
import { AuthCard, FormError } from "@/components/auth/AuthCard";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/";

  useEffect(() => {
    if (readSession() !== null) router.replace(next);
  }, [next, router]);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [orgId, setOrgId] = useState("");
  const [needsOrg, setNeedsOrg] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.login({
        email,
        password,
        org_id: needsOrg && orgId ? orgId : undefined,
      });
      router.replace(next);
    } catch (err) {
      if (err instanceof ApiError && err.code === "org_selection_required") {
        setNeedsOrg(true);
        setError("This account belongs to several organizations. Enter the one to sign in to.");
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not reach the API. Is the backend running?");
      }
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Welcome back"
      subtitle="Sign in to your organization."
      footer={
        <>
          Don&apos;t have an organization?{" "}
          <Link href="/signup" className="font-semibold text-brand hover:underline">
            Create one
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <FormError message={error} />

        <div>
          <Label>Email</Label>
          <Input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@company.com"
          />
        </div>

        <div>
          <Label>Password</Label>
          <Input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        {needsOrg && (
          <div>
            <Label>Organization ID</Label>
            <Input
              required
              value={orgId}
              onChange={(e) => setOrgId(e.target.value)}
              placeholder="019ed74c-dd87-9e70-5b00-c883628f6562"
              className="font-mono text-xs"
            />
            <p className="mt-1.5 text-xs text-faint">
              Found under Settings → Organization in any org you already belong to.
            </p>
          </div>
        )}

        <Button type="submit" disabled={busy} className="h-11 w-full">
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Sign in
        </Button>
      </form>
    </AuthCard>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="grid h-48 place-items-center">
          <Loader2 className="h-5 w-5 animate-spin text-faint" />
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}

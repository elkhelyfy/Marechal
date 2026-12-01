"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { ApiError, auth } from "@/lib/api";
import { Button, Input, Label } from "@/components/ui";
import { AuthCard, FormError } from "@/components/auth/AuthCard";

const MIN_PASSWORD_LENGTH = 12;

export default function SignupPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const tooShort = password.length > 0 && password.length < MIN_PASSWORD_LENGTH;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await auth.signup({ email, password, name: name.trim() || undefined });
      router.replace("/");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the API. Is the backend running?",
      );
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Create your account"
      subtitle="You'll own a new organization with three environments. Create API keys when you need them."
      footer={
        <>
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-brand hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <FormError message={error} />

        <div>
          <Label>
            Your name <span className="font-normal text-faint">(optional)</span>
          </Label>
          <Input
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoComplete="name"
          />
        </div>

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
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <p
            className={
              tooShort ? "mt-1.5 text-xs text-danger" : "mt-1.5 text-xs text-faint"
            }
          >
            At least {MIN_PASSWORD_LENGTH} characters.
          </p>
        </div>

        <Button type="submit" disabled={busy} className="h-11 w-full">
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Create account
        </Button>
      </form>
    </AuthCard>
  );
}

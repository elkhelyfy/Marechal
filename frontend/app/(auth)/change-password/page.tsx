"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { ApiError, auth } from "@/lib/api";
import { Button, Input, Label } from "@/components/ui";
import { AuthCard, FormError } from "@/components/auth/AuthCard";
import { useSession } from "@/components/SessionProvider";

const MIN_PASSWORD_LENGTH = 12;

export default function ChangePasswordPage() {
  const router = useRouter();
  const { me, reload } = useSession();

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const mismatch = confirm.length > 0 && next !== confirm;
  const forced = me?.user.must_change_password ?? false;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError(null);
    try {
      await auth.changePassword({
        current_password: current,
        new_password: next,
      });
      await reload();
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
      title="Choose a new password"
      subtitle={
        forced
          ? "This account is still on the password an admin generated for it."
          : "Every other session will be signed out."
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <FormError message={error} />

        <div>
          <Label>Current password</Label>
          <Input
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </div>

        <div>
          <Label>New password</Label>
          <Input
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
          <p className="mt-1.5 text-xs text-faint">
            At least {MIN_PASSWORD_LENGTH} characters.
          </p>
        </div>

        <div>
          <Label>Confirm new password</Label>
          <Input
            type="password"
            autoComplete="new-password"
            required
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
          {mismatch && (
            <p className="mt-1.5 text-xs text-danger">Passwords do not match.</p>
          )}
        </div>

        <Button
          type="submit"
          disabled={busy || mismatch}
          className="h-11 w-full"
        >
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Update password
        </Button>
      </form>
    </AuthCard>
  );
}

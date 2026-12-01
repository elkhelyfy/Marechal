"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Building2, Check, KeyRound, Loader2, LogOut } from "lucide-react";
import { ApiError, auth } from "@/lib/api";
import { useSession } from "@/components/SessionProvider";
import { Section } from "@/components/settings/Section";
import { Badge, Button, Card, Input, Label } from "@/components/ui";
import type { MembershipRole } from "@/lib/types";

const MIN_PASSWORD_LENGTH = 12;

const ROLE_TONE: Record<MembershipRole, "purple" | "cyan" | "gray"> = {
  owner: "purple",
  admin: "cyan",
  member: "gray",
};

function formatDateTime(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export default function AccountSettingsPage() {
  const { me, signOut } = useSession();
  const router = useRouter();

  if (!me) return null;

  return (
    <>
      <Section title="Profile" description="Your account, as the API sees it.">
        <Card className="space-y-4">
          <div className="flex items-center gap-4">
            <span className="grid h-14 w-14 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-cyan to-brand text-lg font-bold text-white">
              {(me.user.name ?? me.user.email).slice(0, 2).toUpperCase()}
            </span>
            <div className="min-w-0">
              <p className="truncate font-display text-lg font-bold text-ink">
                {me.user.name ?? me.user.email}
              </p>
              <p className="truncate text-sm text-muted">{me.user.email}</p>
            </div>
          </div>

          <dl className="grid grid-cols-1 gap-4 border-t border-line pt-4 sm:grid-cols-3">
            <Fact label="Role">
              <Badge tone={ROLE_TONE[me.role]}>{me.role}</Badge>
            </Fact>
            <Fact label="Member since">{formatDateTime(me.user.created_at)}</Fact>
            <Fact label="Last sign-in">
              {formatDateTime(me.user.last_login_at)}
            </Fact>
          </dl>

          <p className="text-xs text-faint">
            Name and email are set at signup. The API exposes no route to change
            them yet.
          </p>
        </Card>
      </Section>

      <Section
        title="Organizations"
        description="Every organization this account belongs to."
      >
        <Card className="p-0">
          <ul className="divide-y divide-line">
            {me.organizations.map((org) => (
              <OrgRow
                key={org.org_id}
                orgId={org.org_id}
                role={org.role}
                current={org.org_id === me.org_id}
              />
            ))}
          </ul>
        </Card>
      </Section>

      <Section
        title="Permissions"
        description="What your role allows. The backend re-checks each one on the request that uses it."
      >
        <Card>
          <div className="flex flex-wrap gap-1.5">
            {me.permissions.map((permission) => (
              <span
                key={permission}
                className="rounded-sm bg-panel px-2 py-1 font-mono text-[11px] text-muted"
              >
                {permission}
              </span>
            ))}
          </div>
        </Card>
      </Section>

      <ChangePassword />

      <Section title="Session">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-line bg-white p-6">
          <div>
            <p className="font-bold text-ink">Sign out</p>
            <p className="text-sm text-muted">
              Revokes this browser&apos;s refresh token.
            </p>
          </div>
          <Button
            variant="outline"
            onClick={async () => {
              await signOut();
              router.replace("/login");
            }}
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </Button>
        </div>
      </Section>
    </>
  );
}

function Fact({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <dt className="text-[11px] font-bold uppercase tracking-widest text-faint">
        {label}
      </dt>
      <dd className="mt-1 text-sm text-ink">{children}</dd>
    </div>
  );
}

function OrgRow({
  orgId,
  role,
  current,
}: {
  orgId: string;
  role: MembershipRole;
  current: boolean;
}) {
  const { reload } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function switchTo() {
    setBusy(true);
    setError(null);
    try {
      await auth.switchOrg(orgId);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not switch.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-wrap items-center justify-between gap-4 px-6 py-4">
      <div className="flex min-w-0 items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-md bg-panel text-muted">
          <Building2 className="h-4 w-4" strokeWidth={1.75} />
        </span>
        <div className="min-w-0">
          <p className="truncate font-mono text-sm text-ink">{orgId}</p>
          {error && <p className="text-xs text-danger">{error}</p>}
        </div>
      </div>
      <div className="flex items-center gap-3">
        <Badge tone={ROLE_TONE[role]}>{role}</Badge>
        {current ? (
          <span className="flex items-center gap-1.5 text-sm font-semibold text-brand">
            <Check className="h-4 w-4" />
            Current
          </span>
        ) : (
          <Button size="sm" variant="outline" disabled={busy} onClick={switchTo}>
            {busy && <Loader2 className="h-3 w-3 animate-spin" />}
            Switch
          </Button>
        )}
      </div>
    </li>
  );
}

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const mismatch = confirm.length > 0 && next !== confirm;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError(null);
    setDone(false);
    try {
      await auth.changePassword({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setConfirm("");
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      title="Password"
      description="Changing it revokes every other session. This tab stays signed in."
    >
      <Card>
        <form onSubmit={submit} className="max-w-md space-y-4">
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

          {error && <p className="text-sm text-danger">{error}</p>}
          {done && (
            <p className="flex items-center gap-1.5 text-sm font-semibold text-brand">
              <Check className="h-4 w-4" />
              Password updated.
            </p>
          )}

          <Button type="submit" disabled={busy || mismatch}>
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <KeyRound className="h-4 w-4" />
            )}
            Update password
          </Button>
        </form>
      </Card>
    </Section>
  );
}

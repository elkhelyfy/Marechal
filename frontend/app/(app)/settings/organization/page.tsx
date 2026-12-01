"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Loader2,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { ApiError, environments as environmentsApi, members as membersApi } from "@/lib/api";
import { useSession } from "@/components/SessionProvider";
import { Section } from "@/components/settings/Section";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  Label,
  Select,
} from "@/components/ui";
import type {
  Environment,
  Member,
  MembershipRole,
  ProvisionedUser,
} from "@/lib/types";

const ROLE_TONE: Record<MembershipRole, "purple" | "cyan" | "gray"> = {
  owner: "purple",
  admin: "cyan",
  member: "gray",
};

const ROLES: MembershipRole[] = ["owner", "admin", "member"];

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function OrganizationSettingsPage() {
  const { me, can } = useSession();

  const [members, setMembers] = useState<Member[] | null>(null);
  const [envs, setEnvs] = useState<Environment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inviting, setInviting] = useState(false);
  const [provisioned, setProvisioned] = useState<ProvisionedUser | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const reloadMembers = async () => setReloadKey((k) => k + 1);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await membersApi.list();
        if (!cancelled) {
          setMembers(list);
          setError(null);
        }
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : "Could not load members.");
        setMembers([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await environmentsApi.list();
        if (!cancelled) setEnvs(list);
      } catch {
        if (!cancelled) setEnvs([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const canInvite = can("member:invite");

  return (
    <>
      <Section
        title="Organization"
        description="The id every API call is scoped to."
      >
        <Card className="space-y-4">
          <div>
            <Label>Name</Label>
            <p className="text-sm font-semibold text-ink">{me?.org_name ?? "—"}</p>
          </div>
          <div className="max-w-md">
            <Label>Organization ID</Label>
            <CopyableId value={me?.org_id ?? ""} />
          </div>
          <div>
            <Label>Your role</Label>
            {me && <Badge tone={ROLE_TONE[me.role]}>{me.role}</Badge>}
          </div>
          <p className="text-xs text-faint">
            The name defaults to the owner&apos;s email, since signup does not ask
            for one. There is no route to change it yet — `org:update` exists as a
            permission but no endpoint uses it.
          </p>
        </Card>
      </Section>

      <Section
        title="Environments"
        description="Every environment-scoped request names one of these. All three are created with the organization and cannot be added, renamed or removed."
      >
        <Card className="p-0">
          {envs === null ? (
            <Loading />
          ) : (
            <>
              {envs.length === 0 && (
                <p className="flex items-start gap-2.5 border-b border-line px-6 py-4 text-xs leading-relaxed text-amber-800">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>
                    <span className="font-bold">
                      This organization has no environments.
                    </span>{" "}
                    That should not happen — signup creates all three. Collections,
                    uploads and queries will all report &quot;no environment&quot;
                    until this is repaired server-side.
                  </span>
                </p>
              )}
              <ul className="divide-y divide-line">
                {envs.map((env) => (
                  <li
                    key={env.id}
                    className="flex flex-wrap items-center justify-between gap-3 px-6 py-4"
                  >
                    <span className="text-sm font-bold text-ink">{env.kind}</span>
                    <span className="font-mono text-xs text-muted">{env.id}</span>
                  </li>
                ))}
              </ul>
              <p className="border-t border-line px-6 py-4 text-xs leading-relaxed text-faint">
                The kind is not a label: it is the <code>env</code> parameter on
                every request, the API key prefix (<code>mar_prod_…</code>) and the
                promotion order. That is why the set is fixed rather than something
                you name.
              </p>
            </>
          )}
        </Card>
      </Section>

      <Section
        title="Team Members"
        action={
          canInvite && (
            <Button onClick={() => setInviting(true)}>
              <Plus className="h-4 w-4" />
              Invite Member
            </Button>
          )
        }
      >
        {inviting && (
          <InviteForm
            onCancel={() => setInviting(false)}
            onDone={(result) => {
              setInviting(false);
              setProvisioned(result);
              void reloadMembers();
            }}
          />
        )}

        {provisioned && (
          <ProvisionedNotice
            result={provisioned}
            onDismiss={() => setProvisioned(null)}
          />
        )}

        {error && (
          <p className="mb-4 rounded-lg border border-danger/20 bg-danger/5 px-3.5 py-3 text-sm text-danger">
            {error}
          </p>
        )}

        <Card className="p-0">
          {members === null ? (
            <Loading />
          ) : members.length === 0 ? (
            <EmptyState
              icon={<Plus className="h-8 w-8" strokeWidth={1.5} />}
              title="No members"
              description="Invite someone to your organization."
            />
          ) : (
            <ul className="divide-y divide-line">
              {members.map((member) => (
                <MemberRow
                  key={member.user_id}
                  member={member}
                  isSelf={member.user_id === me?.user.id}
                  onChanged={reloadMembers}
                />
              ))}
            </ul>
          )}
        </Card>
      </Section>
    </>
  );
}

function Loading() {
  return (
    <div className="grid place-items-center py-12">
      <Loader2 className="h-5 w-5 animate-spin text-faint" />
    </div>
  );
}

function CopyableId({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    await navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className="flex items-center gap-2">
      <input
        readOnly
        value={value}
        className="h-11 w-full rounded-lg border border-line bg-canvas px-3.5 font-mono text-sm text-muted focus:outline-none"
      />
      <button
        onClick={copy}
        title="Copy organization ID"
        aria-label="Copy organization ID"
        className="grid h-11 w-11 shrink-0 place-items-center rounded-lg border border-line-strong text-muted hover:border-brand hover:text-brand cursor-pointer"
      >
        {copied ? <Check className="h-4 w-4 text-brand" /> : <Copy className="h-4 w-4" />}
      </button>
    </div>
  );
}

function MemberRow({
  member,
  isSelf,
  onChanged,
}: {
  member: Member;
  isSelf: boolean;
  onChanged: () => Promise<void>;
}) {
  const { me, can } = useSession();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isOwnerActor = me?.role === "owner";
  const targetsOwner = member.role === "owner";
  const canEditRole =
    can("member:update_role") && !isSelf && (isOwnerActor || !targetsOwner);
  const canRemove =
    can("member:remove") && !isSelf && (isOwnerActor || !targetsOwner);

  const roleOptions = isOwnerActor ? ROLES : ROLES.filter((r) => r !== "owner");

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await onChanged();
      setConfirming(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="px-6 py-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-md bg-gradient-to-br from-cyan to-brand text-sm font-bold text-white">
            {(member.name ?? member.email).slice(0, 2).toUpperCase()}
          </span>
          <div className="min-w-0">
            <p className="truncate font-bold text-ink">
              {member.name ?? member.email}
              {isSelf && (
                <span className="ml-2 text-xs font-semibold text-faint">you</span>
              )}
            </p>
            <p className="truncate text-sm text-muted">{member.email}</p>
          </div>
        </div>

        <div className="flex items-center gap-4">
          {member.must_change_password && (
            <Badge tone="gray">provisional password</Badge>
          )}

          {canEditRole ? (
            <Select
              value={member.role}
              disabled={busy}
              onChange={(e) =>
                act(() =>
                  membersApi.updateRole(
                    member.user_id,
                    e.target.value as MembershipRole,
                  ),
                )
              }
              className="h-9 w-32 text-xs"
            >
              {roleOptions.map((role) => (
                <option key={role} value={role}>
                  {role}
                </option>
              ))}
            </Select>
          ) : (
            <Badge tone={ROLE_TONE[member.role]}>{member.role}</Badge>
          )}

          <span className="text-sm text-muted">{formatDate(member.joined_at)}</span>

          {canRemove &&
            (confirming ? (
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busy}
                  onClick={() => act(() => membersApi.remove(member.user_id))}
                >
                  {busy && <Loader2 className="h-3 w-3 animate-spin" />}
                  Remove
                </Button>
                <button
                  onClick={() => setConfirming(false)}
                  aria-label="Cancel"
                  className="text-faint hover:text-ink cursor-pointer"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <button
                onClick={() => setConfirming(true)}
                aria-label={`Remove ${member.email}`}
                className="text-faint hover:text-danger cursor-pointer"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            ))}
        </div>
      </div>

      {error && <p className="mt-2 text-sm text-danger">{error}</p>}
    </li>
  );
}

function InviteForm({
  onCancel,
  onDone,
}: {
  onCancel: () => void;
  onDone: (result: ProvisionedUser) => void;
}) {
  const { me } = useSession();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<MembershipRole>("member");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const roleOptions =
    me?.role === "owner" ? ROLES : ROLES.filter((r) => r !== "owner");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(
        await membersApi.invite({ email, role, name: name.trim() || undefined }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add that member.");
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="mb-4 rounded-xl border border-brand/20 bg-brand-soft/40 p-5"
    >
      <h3 className="font-display text-base font-bold text-ink">Invite a member</h3>
      <p className="mt-0.5 text-sm text-muted">
        A new account gets a generated password, shown once. An existing account
        keeps the one it has.
      </p>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <Label>Email</Label>
          <Input
            type="email"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="teammate@company.com"
          />
        </div>
        <div>
          <Label>Role</Label>
          <Select
            value={role}
            onChange={(e) => setRole(e.target.value as MembershipRole)}
          >
            {roleOptions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </Select>
        </div>
        <div className="sm:col-span-3">
          <Label>
            Name <span className="font-normal text-faint">(optional)</span>
          </Label>
          <Input
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
      </div>

      {error && <p className="mt-3 text-sm text-danger">{error}</p>}

      <div className="mt-4 flex gap-3">
        <Button type="submit" disabled={busy}>
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          Add member
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function ProvisionedNotice({
  result,
  onDismiss,
}: {
  result: ProvisionedUser;
  onDismiss: () => void;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    if (!result.default_password) return;
    await navigator.clipboard.writeText(result.default_password);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className="mb-4 rounded-xl border border-brand/20 bg-brand-soft/40 p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-2.5">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
          <div>
            <p className="font-bold text-ink">
              {result.user.email} added as {result.role}
            </p>
            {result.default_password ? (
              <>
                <p className="mt-0.5 text-sm text-muted">
                  Send them this password. It is shown once and they must change
                  it on first sign-in.
                </p>
                <div className="mt-3 flex items-center gap-2">
                  <code className="rounded-md border border-line bg-white px-3 py-1.5 font-mono text-sm text-ink">
                    {result.default_password}
                  </code>
                  <button
                    onClick={copy}
                    className="flex items-center gap-1.5 text-xs font-semibold text-muted hover:text-brand cursor-pointer"
                  >
                    {copied ? (
                      <>
                        <Check className="h-3.5 w-3.5" /> Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" /> Copy
                      </>
                    )}
                  </button>
                </div>
              </>
            ) : (
              <p className="mt-0.5 text-sm text-muted">
                They already had an account, so they keep their existing password.
              </p>
            )}
          </div>
        </div>
        <button
          onClick={onDismiss}
          aria-label="Dismiss"
          className="text-faint hover:text-ink cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}

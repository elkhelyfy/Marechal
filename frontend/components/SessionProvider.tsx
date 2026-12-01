"use client";

import {
  createContext,
  use,
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { ApiError, auth } from "@/lib/api";
import { clearSession, readSession, subscribe } from "@/lib/session";
import type { Me } from "@/lib/types";

interface SessionValue {
  status: "loading" | "authenticated" | "anonymous";
  me: Me | null;
  error: string | null;
  reload: () => Promise<void>;
  signOut: () => Promise<void>;
  can: (permission: string) => boolean;
}

const SessionContext = createContext<SessionValue | null>(null);

const UNRESOLVED = Symbol("session-unresolved");

type TokenSnapshot = string | null | typeof UNRESOLVED;

function readToken(): string | null {
  return readSession()?.access_token ?? null;
}

function unresolvedToken(): TokenSnapshot {
  return UNRESOLVED;
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const token = useSyncExternalStore<TokenSnapshot>(
    subscribe,
    readToken,
    unresolvedToken,
  );

  const [record, setRecord] = useState<{ token: string; me: Me } | null>(null);
  const [rejected, setRejected] = useState<string | null>(null);
  const [transportError, setTransportError] = useState<string | null>(null);

  const me = record && record.token === token ? record.me : null;
  const status: SessionValue["status"] =
    token === UNRESOLVED
      ? "loading"
      : token === null
        ? "anonymous"
        : me
          ? "authenticated"
          : rejected === token
            ? "anonymous"
            : "loading";

  useEffect(() => {
    if (
      token === UNRESOLVED ||
      token === null ||
      me !== null ||
      rejected === token ||
      transportError !== null
    ) {
      return;
    }

    let cancelled = false;
    void (async () => {
      try {
        const fetched = await auth.me();
        if (!cancelled) setRecord({ token, me: fetched });
      } catch (error) {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 401) {
          setRejected(token);
          clearSession();
          return;
        }
        setTransportError(
          error instanceof ApiError
            ? error.message
            : "Could not reach the API. Check that the backend is running.",
        );
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [token, me, rejected, transportError]);

  const reload = useCallback(async () => {
    const current = readToken();
    if (current === null) return;
    setTransportError(null);
    try {
      setRecord({ token: current, me: await auth.me() });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setRejected(current);
        clearSession();
        return;
      }
      setTransportError(
        error instanceof ApiError
          ? error.message
          : "Could not reach the API. Check that the backend is running.",
      );
    }
  }, []);

  const signOut = useCallback(async () => {
    await auth.logout();
    setRecord(null);
    setRejected(null);
    setTransportError(null);
  }, []);

  const value = useMemo<SessionValue>(
    () => ({
      status,
      me,
      error: transportError,
      reload,
      signOut,
      can: (permission) => me?.permissions.includes(permission) ?? false,
    }),
    [status, me, transportError, reload, signOut],
  );

  return <SessionContext value={value}>{children}</SessionContext>;
}

export function useSession(): SessionValue {
  const value = use(SessionContext);
  if (!value) {
    throw new Error("useSession must be used inside <SessionProvider>");
  }
  return value;
}

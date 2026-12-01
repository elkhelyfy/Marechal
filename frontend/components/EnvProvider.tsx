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
import { environments as environmentsApi } from "@/lib/api";
import type { Environment, EnvironmentKind } from "@/lib/types";

export const ENV_ORDER: readonly EnvironmentKind[] = [
  "development",
  "staging",
  "production",
];

const STORAGE_KEY = "marechal:env";

export const ENV_ABBREVIATION: Record<EnvironmentKind, string> = {
  development: "DEV",
  staging: "STG",
  production: "PROD",
};

export const ENV_LABEL: Record<EnvironmentKind, string> = {
  development: "Development",
  staging: "Staging",
  production: "Production",
};

function isEnvironmentKind(value: string | null): value is EnvironmentKind {
  return value !== null && (ENV_ORDER as readonly string[]).includes(value);
}

const listeners = new Set<() => void>();

function subscribe(onChange: () => void) {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

function readStoredEnv(): EnvironmentKind {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return isEnvironmentKind(stored) ? stored : "development";
}

function serverEnv(): EnvironmentKind {
  return "development";
}

function writeStoredEnv(next: EnvironmentKind) {
  window.localStorage.setItem(STORAGE_KEY, next);
  for (const listener of listeners) listener();
}

interface EnvValue {
  env: EnvironmentKind;
  setEnv: (env: EnvironmentKind) => void;
  environments: Environment[] | null;
  refreshEnvironments: () => void;
}

const EnvContext = createContext<EnvValue | null>(null);

export function EnvProvider({ children }: { children: React.ReactNode }) {
  const env = useSyncExternalStore(subscribe, readStoredEnv, serverEnv);
  const [environments, setEnvironments] = useState<Environment[] | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const list = await environmentsApi.list();
        if (cancelled) return;
        setEnvironments(
          [...list].sort(
            (a, b) => ENV_ORDER.indexOf(a.kind) - ENV_ORDER.indexOf(b.kind),
          ),
        );
      } catch {
        if (!cancelled) setEnvironments(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const refreshEnvironments = useCallback(() => setReloadKey((k) => k + 1), []);

  const value = useMemo<EnvValue>(
    () => ({ env, setEnv: writeStoredEnv, environments, refreshEnvironments }),
    [env, environments, refreshEnvironments],
  );

  return <EnvContext value={value}>{children}</EnvContext>;
}

export function useEnv(): EnvValue {
  const value = use(EnvContext);
  if (!value) {
    throw new Error("useEnv must be used inside <EnvProvider>");
  }
  return value;
}

export function useEnvKinds(): readonly EnvironmentKind[] {
  const { environments } = useEnv();
  return environments === null ? ENV_ORDER : environments.map((e) => e.kind);
}

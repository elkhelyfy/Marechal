import type { TokenPair } from "./types";

const KEY = "marechal:session";

export interface StoredSession {
  access_token: string;
  refresh_token: string;
  expires_at: string;
  org_id: string;
}

const listeners = new Set<() => void>();

export function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  if (typeof window !== "undefined") {
    window.addEventListener("storage", fn);
  }
  return () => {
    listeners.delete(fn);
    if (typeof window !== "undefined") {
      window.removeEventListener("storage", fn);
    }
  };
}

function emit() {
  for (const fn of listeners) fn();
}

export function readSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as StoredSession) : null;
  } catch {
    return null;
  }
}

export function writeSession(pair: TokenPair): void {
  if (typeof window === "undefined") return;
  const stored: StoredSession = {
    access_token: pair.access_token,
    refresh_token: pair.refresh_token,
    expires_at: pair.expires_at,
    org_id: pair.org_id,
  };
  window.localStorage.setItem(KEY, JSON.stringify(stored));
  emit();
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(KEY);
  emit();
}

export function accessToken(): string | null {
  return readSession()?.access_token ?? null;
}

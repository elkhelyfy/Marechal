export type RuntimeEnv = {
  apiUrl: string;
  maxUploadMb: number;
};

declare global {
  interface Window {
    __RUNTIME_ENV__?: RuntimeEnv;
  }
}

const DEFAULT_API_URL = "http://localhost:8000";
const DEFAULT_MAX_UPLOAD_MB = 100;

export function readServerEnv(): RuntimeEnv {
  return {
    apiUrl: (process.env.API_URL || DEFAULT_API_URL).replace(/\/+$/, ""),
    maxUploadMb: Number(process.env.MAX_UPLOAD_MB) || DEFAULT_MAX_UPLOAD_MB,
  };
}

export function getRuntimeEnv(): RuntimeEnv {
  if (typeof window !== "undefined" && window.__RUNTIME_ENV__) {
    return window.__RUNTIME_ENV__;
  }
  return readServerEnv();
}

export function runtimeEnvScript(): string {
  const json = JSON.stringify(readServerEnv()).replace(/</g, "\\u003c");
  return `window.__RUNTIME_ENV__=${json};`;
}

import type { Endpoint, EndpointParam } from "@/lib/playground-endpoints";

export type ParamValue = string | boolean | File | File[] | undefined;
export type ParamValues = Record<string, ParamValue>;

export function isRequestValid(endpoint: Endpoint, values: ParamValues): boolean {
  const required = [
    ...endpoint.pathParams,
    ...(endpoint.queryParams ?? []),
    ...(endpoint.bodyParams ?? []),
  ].filter((p) => p.required);
  return required.every((p) => {
    const v = values[p.name];
    if (p.kind === "file") return v instanceof File;
    if (p.kind === "files") return Array.isArray(v) && v.length > 0;
    return typeof v === "string" && v.trim() !== "";
  });
}

function resolvePath(endpoint: Endpoint, values: ParamValues): string {
  let path = endpoint.path;
  for (const p of endpoint.pathParams) {
    const v = values[p.name];
    path = path.replace(`{${p.name}}`, encodeURIComponent(typeof v === "string" ? v : ""));
  }
  return path;
}

function queryString(endpoint: Endpoint, values: ParamValues): string {
  const params = new URLSearchParams();
  for (const p of endpoint.queryParams ?? []) {
    const v = values[p.name];
    if (typeof v === "string" && v.trim() !== "") params.set(p.name, v.trim());
    else if (typeof v === "boolean" && v !== p.default) params.set(p.name, String(v));
  }
  const s = params.toString();
  return s ? `?${s}` : "";
}

function coerceJsonValue(param: EndpointParam, raw: string): unknown {
  switch (param.kind) {
    case "int":
      return Number.parseInt(raw, 10);
    case "float":
      return Number.parseFloat(raw);
    case "boolean":
      return raw === "true";
    case "uuid[]":
      return raw.split(",").map((s) => s.trim()).filter(Boolean);
    default:
      return raw;
  }
}

function jsonBody(endpoint: Endpoint, values: ParamValues): Record<string, unknown> | null {
  const params = endpoint.bodyParams ?? [];
  if (params.length === 0) return null;
  const body: Record<string, unknown> = {};
  for (const p of params) {
    const v = values[p.name];
    if (typeof v !== "string" || v.trim() === "") continue;
    if (p.name === "metadata") {
      try {
        body[p.name] = JSON.parse(v);
      } catch {
        body[p.name] = v;
      }
      continue;
    }
    body[p.name] = coerceJsonValue(p, v);
  }
  return body;
}

function multipartBody(endpoint: Endpoint, values: ParamValues): FormData {
  const form = new FormData();
  for (const p of endpoint.bodyParams ?? []) {
    const v = values[p.name];
    if (p.kind === "file" && v instanceof File) form.append(p.name, v);
    else if (p.kind === "files" && Array.isArray(v)) v.forEach((f) => form.append("files", f));
    else if (typeof v === "string" && v.trim() !== "") form.set(p.name, v);
  }
  return form;
}

export type BuiltRequest = {
  url: string;
  init: RequestInit;
  curl: string;
};

export function buildRequest(
  baseUrl: string,
  endpoint: Endpoint,
  apiKey: string,
  values: ParamValues,
): BuiltRequest {
  const path = `/api/v1${resolvePath(endpoint, values)}${queryString(endpoint, values)}`;
  const url = `${baseUrl}${path}`;
  const isMultipart = endpoint.bodyType === "multipart";

  const headers: Record<string, string> = { Authorization: `Bearer ${apiKey || "<api-key>"}` };
  let body: BodyInit | undefined;
  let curlBody = "";

  if (isMultipart) {
    if (apiKey) body = multipartBody(endpoint, values);
    const parts = (endpoint.bodyParams ?? [])
      .map((p) => {
        const v = values[p.name];
        if (p.kind === "file") return v instanceof File ? `  -F "${p.name}=@${v.name}"` : null;
        if (p.kind === "files")
          return Array.isArray(v) && v.length
            ? v.map((f) => `  -F "files=@${f.name}"`).join(" \\\n")
            : null;
        if (typeof v === "string" && v.trim() !== "") return `  -F "${p.name}=${v}"`;
        return null;
      })
      .filter((x): x is string => x !== null);
    curlBody = parts.length ? ` \\\n${parts.join(" \\\n")}` : "";
  } else {
    const json = jsonBody(endpoint, values);
    if (json && Object.keys(json).length > 0) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(json);
      curlBody = ` \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(json, null, 2)}'`;
    }
  }

  const curl =
    `curl -X ${endpoint.method} "${url}" \\\n` +
    `  -H "Authorization: Bearer ${apiKey || "<api-key>"}"` +
    curlBody;

  return { url, init: { method: endpoint.method, headers, body }, curl };
}

export type SendResult = {
  status: number;
  ok: boolean;
  bodyText: string;
  ms: number;
};

export async function sendRequest(built: BuiltRequest): Promise<SendResult> {
  const start = performance.now();
  const res = await fetch(built.url, built.init);
  const ms = Math.round(performance.now() - start);
  const text = await res.text();
  let bodyText = text;
  try {
    bodyText = JSON.stringify(JSON.parse(text), null, 2);
  } catch {
  }
  return { status: res.status, ok: res.ok, bodyText, ms };
}

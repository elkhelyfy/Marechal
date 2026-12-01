"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Eye, EyeOff, Loader2, Search, Send, X } from "lucide-react";
import { API_BASE_URL } from "@/lib/api";
import {
  ENDPOINTS,
  ENDPOINT_GROUPS,
  type Endpoint,
  type EndpointParam,
  type HttpMethod,
} from "@/lib/playground-endpoints";
import {
  buildRequest,
  isRequestValid,
  sendRequest,
  type ParamValues,
  type SendResult,
} from "@/lib/playground-request";
import { Badge, Button, CopyButton, Input, Label, PageTitle, Select } from "@/components/ui";
import { JsonView } from "@/components/JsonView";
import { cn } from "@/lib/cn";

function looksLikeJson(text: string): boolean {
  const t = text.trimStart();
  return t.startsWith("{") || t.startsWith("[");
}

const METHOD_STYLE: Record<HttpMethod, string> = {
  GET: "bg-blue-100 text-blue-700",
  POST: "bg-green-100 text-green-700",
  PUT: "bg-purple-100 text-purple-700",
  PATCH: "bg-amber-100 text-amber-700",
  DELETE: "bg-red-100 text-red-700",
};

function MethodPill({ method, className }: { method: HttpMethod; className?: string }) {
  return (
    <span
      className={cn(
        "shrink-0 rounded-sm px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide",
        METHOD_STYLE[method],
        className,
      )}
    >
      {method}
    </span>
  );
}

function PathLabel({ path, className }: { path: string; className?: string }) {
  const parts = path.split(/(\{[^}]+\})/g);
  return (
    <span className={cn("font-mono", className)}>
      {parts.map((part, i) =>
        part.startsWith("{") ? (
          <span key={i} className="text-brand">
            :{part.slice(1, -1)}
          </span>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </span>
  );
}

function Section({
  title,
  icon,
  defaultOpen = true,
  children,
}: {
  title: string;
  icon?: React.ReactNode;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="border-b border-line py-4">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-faint cursor-pointer"
      >
        {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        {icon}
        {title}
      </button>
      {open && <div className="mt-3 space-y-4">{children}</div>}
    </div>
  );
}

function ParamField({
  param,
  value,
  onChange,
}: {
  param: EndpointParam;
  value: string | undefined;
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <Label className="flex items-baseline gap-2 font-mono text-xs">
        {param.name}
        <span className="font-sans text-[11px] font-normal text-faint">{param.kind}</span>
        {param.required && <span className="font-sans text-[11px] font-bold text-danger">Required</span>}
      </Label>
      {param.description && <p className="mb-1.5 text-xs text-faint">{param.description}</p>}
      {param.kind === "enum" ? (
        <Select value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
          <option value="">Select…</option>
          {param.enumValues?.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </Select>
      ) : param.kind === "boolean" ? (
        <Select value={value ?? String(param.default ?? "false")} onChange={(e) => onChange(e.target.value)}>
          <option value="false">false</option>
          <option value="true">true</option>
        </Select>
      ) : (
        <Input
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={param.placeholder}
          type={param.kind === "int" || param.kind === "float" ? "number" : "text"}
          autoComplete="off"
        />
      )}
    </div>
  );
}

function FileField({
  param,
  onChange,
}: {
  param: EndpointParam;
  onChange: (files: FileList | null) => void;
}) {
  return (
    <div>
      <Label className="flex items-baseline gap-2 font-mono text-xs">
        {param.name}
        {param.required && <span className="font-sans text-[11px] font-bold text-danger">Required</span>}
      </Label>
      {param.description && <p className="mb-1.5 text-xs text-faint">{param.description}</p>}
      <input
        type="file"
        multiple={param.kind === "files"}
        onChange={(e) => onChange(e.target.files)}
        className="block w-full text-xs text-muted file:mr-3 file:rounded-md file:border-0 file:bg-panel file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-ink hover:file:bg-line"
      />
    </div>
  );
}

export default function PlaygroundPage() {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState(ENDPOINTS[0].id);
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [values, setValues] = useState<ParamValues>({});
  const [showOptional, setShowOptional] = useState(false);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<SendResult | { error: string } | null>(null);

  const [curlPct, setCurlPct] = useState(45);
  const splitRef = useRef<HTMLDivElement>(null);

  const onDragStart = useCallback((e: React.PointerEvent) => {
    e.preventDefault();
    const container = splitRef.current;
    if (!container) return;
    const rect = container.getBoundingClientRect();

    function onMove(ev: PointerEvent) {
      const pct = ((ev.clientY - rect.top) / rect.height) * 100;
      setCurlPct(Math.min(85, Math.max(15, pct)));
    }
    function onUp() {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }, []);

  const endpoint = useMemo(
    () => ENDPOINTS.find((e) => e.id === selectedId) ?? ENDPOINTS[0],
    [selectedId],
  );

  const [formFor, setFormFor] = useState(selectedId);
  if (formFor !== selectedId) {
    setFormFor(selectedId);
    setValues({});
    setShowOptional(false);
    setResult(null);
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return ENDPOINTS;
    return ENDPOINTS.filter(
      (e) =>
        e.summary.toLowerCase().includes(q) ||
        e.path.toLowerCase().includes(q) ||
        e.group.toLowerCase().includes(q),
    );
  }, [search]);

  const bodyRequired = (endpoint.bodyParams ?? []).filter((p) => p.required);
  const bodyOptional = (endpoint.bodyParams ?? []).filter((p) => !p.required);

  function setValue(name: string, v: string | File | File[] | undefined) {
    setValues((prev) => ({ ...prev, [name]: v }));
  }

  const built = useMemo(
    () => buildRequest(API_BASE_URL, endpoint, apiKey, values),
    [endpoint, apiKey, values],
  );
  const valid = apiKey.trim() !== "" && isRequestValid(endpoint, values);

  async function onSend() {
    setSending(true);
    setResult(null);
    try {
      setResult(await sendRequest(built));
    } catch (err) {
      setResult({ error: err instanceof Error ? err.message : "Request failed." });
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <header className="frosted flex h-14 shrink-0 items-center justify-between border-b border-line px-8">
        <PageTitle>api playground</PageTitle>
      </header>
      <p className="border-b border-line px-8 py-4 text-sm text-muted">
        Build, send, and inspect requests against every Marechal data-plane endpoint (
        <code className="rounded bg-panel px-1 py-0.5 font-mono text-xs">/api/v1</code>).
      </p>

      <div className="flex flex-1 overflow-hidden">
        <aside className="flex w-64 shrink-0 flex-col border-r border-line">
          <div className="border-b border-line p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-faint" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search endpoints…"
                autoComplete="off"
                className="h-8 w-full rounded-md border border-line-strong bg-white pl-8 pr-2 text-xs text-ink placeholder:text-faint focus:border-brand focus:outline-none"
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto scroll-thin p-2">
            {ENDPOINT_GROUPS.map((group) => {
              const items = filtered.filter((e) => e.group === group);
              if (items.length === 0) return null;
              return (
                <div key={group} className="mb-1">
                  <p className="px-2 py-1.5 text-[10px] font-bold uppercase tracking-widest text-faint">
                    {group} <span className="text-faint/70">{items.length}</span>
                  </p>
                  {items.map((e) => (
                    <button
                      key={e.id}
                      type="button"
                      onClick={() => setSelectedId(e.id)}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs font-semibold cursor-pointer",
                        e.id === selectedId ? "bg-brand-soft text-brand" : "text-ink hover:bg-panel",
                      )}
                    >
                      <MethodPill method={e.method} />
                      <span className="truncate">{e.summary}</span>
                    </button>
                  ))}
                </div>
              );
            })}
          </div>
        </aside>

        <section className="w-[420px] shrink-0 overflow-y-auto scroll-thin border-r border-line px-6 py-5">
          <div className="flex items-center gap-2">
            <MethodPill method={endpoint.method} />
            <PathLabel path={`/api/v1${endpoint.path}`} className="text-sm font-bold text-ink" />
            <CopyButton value={`/api/v1${endpoint.path}`} label="Copy path" />
          </div>
          <p className="mt-2 text-sm text-muted">{endpoint.description}</p>

          <Section title="Authentication" icon={<span className="mr-0.5">🔒</span>}>
            <div>
              <Label>
                Authorization <span className="font-normal text-faint">Bearer token</span>{" "}
                <span className="text-danger">Required</span>
              </Label>
              <p className="mb-1.5 text-xs text-faint">
                Paste a key with the <code className="font-mono">{endpoint.scope}</code> scope. It
                stays in this tab only — never stored, never sent anywhere else.
              </p>
              <div className="relative">
                <Input
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  type={showKey ? "text" : "password"}
                  placeholder="mar_dev_…"
                  autoComplete="new-password"
                  className="pr-10 font-mono"
                />
                <button
                  type="button"
                  onClick={() => setShowKey((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-faint hover:text-ink cursor-pointer"
                >
                  {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
          </Section>

          {endpoint.pathParams.length > 0 && (
            <Section title="Path parameters">
              {endpoint.pathParams.map((p) => (
                <ParamField
                  key={p.name}
                  param={p}
                  value={values[p.name] as string | undefined}
                  onChange={(v) => setValue(p.name, v)}
                />
              ))}
            </Section>
          )}

          {(endpoint.queryParams?.length ?? 0) > 0 && (
            <Section title="Query parameters" defaultOpen={false}>
              {endpoint.queryParams!.map((p) => (
                <ParamField
                  key={p.name}
                  param={p}
                  value={values[p.name] as string | undefined}
                  onChange={(v) => setValue(p.name, v)}
                />
              ))}
            </Section>
          )}

          {(endpoint.bodyParams?.length ?? 0) > 0 && (
            <Section title="Body">
              {bodyRequired.map((p) =>
                p.kind === "file" || p.kind === "files" ? (
                  <FileField
                    key={p.name}
                    param={p}
                    onChange={(files) =>
                      setValue(
                        p.name,
                        p.kind === "files"
                          ? Array.from(files ?? [])
                          : (files?.[0] as File | undefined),
                      )
                    }
                  />
                ) : (
                  <ParamField
                    key={p.name}
                    param={p}
                    value={values[p.name] as string | undefined}
                    onChange={(v) => setValue(p.name, v)}
                  />
                ),
              )}

              {bodyOptional.length > 0 && !showOptional && (
                <button
                  type="button"
                  onClick={() => setShowOptional(true)}
                  className="flex w-full items-center gap-1.5 rounded-md bg-panel px-3 py-2 text-left text-xs text-muted hover:text-ink cursor-pointer"
                >
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                  <span>
                    <span className="font-semibold text-ink">
                      {bodyOptional.length} more optional propert
                      {bodyOptional.length === 1 ? "y" : "ies"}
                    </span>{" "}
                    {bodyOptional.map((p) => p.name).join(", ")}
                  </span>
                </button>
              )}
              {showOptional &&
                bodyOptional.map((p) => (
                  <ParamField
                    key={p.name}
                    param={p}
                    value={values[p.name] as string | undefined}
                    onChange={(v) => setValue(p.name, v)}
                  />
                ))}
            </Section>
          )}

          <div className="flex gap-3 pt-4">
            <Button
              variant="outline"
              onClick={() => {
                setValues({});
                setResult(null);
              }}
            >
              <X className="h-4 w-4" />
              Clear
            </Button>
            <Button onClick={onSend} disabled={!valid || sending}>
              {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              Send request
            </Button>
          </div>
        </section>

        <aside
          ref={splitRef}
          className="hidden flex-1 flex-col overflow-hidden bg-editor-panel lg:flex"
        >
          <div
            style={{ height: `${curlPct}%` }}
            className="flex flex-col overflow-hidden p-5 pb-3"
          >
            <div className="flex shrink-0 items-center justify-between">
              <div className="flex items-center gap-2">
                <MethodPill method={endpoint.method} className="opacity-90" />
                <span className="text-xs font-semibold text-white/70">cURL</span>
              </div>
              <CopyButton value={built.curl} label="Copy cURL" />
            </div>
            <pre className="mt-3 flex-1 overflow-auto rounded-lg bg-black/30 p-4 font-mono text-xs leading-6 text-white/85 scroll-thin">
              {built.curl}
            </pre>
          </div>

          <div
            onPointerDown={onDragStart}
            title="Drag to resize"
            className="group flex h-3 shrink-0 cursor-row-resize items-center justify-center"
          >
            <div className="h-1 w-10 rounded-full bg-white/15 transition-colors group-hover:bg-white/40" />
          </div>

          <div
            style={{ height: `${100 - curlPct}%` }}
            className="flex flex-col overflow-hidden p-5 pt-3"
          >
            <div className="flex shrink-0 items-center justify-between">
              <span className="text-xs font-semibold text-white/70">Response</span>
              {result && "status" in result && (
                <Badge tone={result.ok ? "green" : "amber"}>{result.status}</Badge>
              )}
            </div>
            <div className="mt-2 flex-1 overflow-auto rounded-lg bg-black/30 p-4 scroll-thin">
              {sending ? (
                <div className="flex items-center gap-2 text-xs text-white/50">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> Sending…
                </div>
              ) : result === null ? (
                <p className="text-xs italic text-white/30">Send a request to see the response here.</p>
              ) : "error" in result ? (
                <p className="font-mono text-xs text-red-300">{result.error}</p>
              ) : (
                <>
                  <p className="mb-2 text-[11px] text-white/40">{result.ms} ms</p>
                  {result.bodyText ? (
                    looksLikeJson(result.bodyText) ? (
                      <JsonView text={result.bodyText} />
                    ) : (
                      <pre className="whitespace-pre-wrap font-mono text-xs leading-6 text-white/85">
                        {result.bodyText}
                      </pre>
                    )
                  ) : (
                    <p className="font-mono text-xs italic text-white/30">(empty body)</p>
                  )}
                </>
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}

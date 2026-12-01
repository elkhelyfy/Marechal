import Link from "next/link";
import { KeyRound, FlaskConical } from "lucide-react";
import { PageTitle, Badge } from "@/components/ui";
import { CodeBlock } from "@/components/docs/CodeBlock";
import { CodeTabs } from "@/components/docs/CodeTabs";
import { Note, Params } from "@/components/docs/Endpoint";
import { MethodTag, type HttpMethod } from "@/components/docs/Method";
import { Reference } from "@/components/docs/Reference";
import { readServerEnv } from "@/lib/runtime-env";

const BASE = readServerEnv().apiUrl;

const TOC: readonly { id: string; label: string; method?: HttpMethod }[] = [
  { id: "overview", label: "Overview" },
  { id: "authentication", label: "Authentication" },
  { id: "scopes", label: "Scopes" },
  { id: "quickstart", label: "Quickstart" },
  { id: "errors", label: "Errors" },
  { id: "idempotency", label: "Idempotency" },

  { id: "setup", label: "Client setup" },
  { id: "collections", label: "Collections" },
  { id: "put-collection", label: "Create or ensure", method: "PUT" },
  { id: "list-collections", label: "List", method: "GET" },
  { id: "get-collection", label: "Get one", method: "GET" },
  { id: "patch-collection", label: "Update", method: "PATCH" },
  { id: "delete-collection", label: "Delete", method: "DELETE" },

  { id: "documents", label: "Documents" },
  { id: "upload-document", label: "Upload", method: "POST" },
  { id: "index-document", label: "Index", method: "POST" },
  { id: "list-documents", label: "List", method: "GET" },
  { id: "get-document", label: "Get one", method: "GET" },
  { id: "download-document", label: "Download", method: "GET" },
  { id: "delete-document", label: "Delete", method: "DELETE" },

  { id: "query", label: "Query" },
  { id: "run-query", label: "Run a query", method: "POST" },
  { id: "query-stream", label: "Stream a query", method: "POST" },
  { id: "search-files", label: "Search files", method: "POST" },

  { id: "jobs", label: "Jobs" },
  { id: "get-job", label: "Get a job", method: "GET" },

  { id: "not-yet", label: "Not available yet" },
];

const ERRORS: readonly { name: string; type: string; description: string }[] = [
  {
    name: "bad_request",
    type: "400",
    description: "Malformed request the schema could not reject more specifically.",
  },
  {
    name: "unauthenticated",
    type: "401",
    description:
      "Missing, malformed, unknown or revoked key. The four are not distinguished, on purpose — telling you which would tell a guesser too.",
  },
  {
    name: "permission_denied",
    type: "403",
    description: "Valid key, but it lacks the scope this endpoint requires.",
  },
  {
    name: "not_found",
    type: "404",
    description: "No such collection, document or job in this key's environment.",
  },
  {
    name: "conflict",
    type: "409",
    description:
      "The write contradicts current state. See the per-endpoint notes — index has two distinct 409s.",
  },
  {
    name: "payload_too_large",
    type: "413",
    description: "Upload exceeds the configured limit.",
  },
  {
    name: "unsupported_media_type",
    type: "415",
    description: "File type this pipeline cannot parse.",
  },
  {
    name: "—",
    type: "422",
    description:
      "Schema validation failure. FastAPI's own body shape, not the envelope above.",
  },
];

export default function DocsPage() {
  return (
    <div className="min-h-full">
      <header className="frosted sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-line px-8">
        <PageTitle>docs</PageTitle>
        <Badge tone="brand">API v1</Badge>
      </header>

      <div className="mx-auto flex max-w-6xl gap-10 px-8 py-8">
        <nav className="sticky top-20 hidden h-[calc(100vh-7rem)] w-64 shrink-0 overflow-y-auto scroll-thin lg:block">
          <p className="text-[11px] font-bold uppercase tracking-wide text-faint">
            On this page
          </p>
          <ul className="mt-3 space-y-0.5">
            {TOC.map((item) => (
              <li key={item.id}>
                {item.method ? (
                  <a
                    href={`#${item.id}`}
                    className="group flex items-center gap-2.5 rounded-md py-1 pl-1 pr-2 text-[13px] text-muted hover:bg-panel hover:text-brand"
                  >
                    <MethodTag method={item.method} size="sm" />
                    <span className="truncate">{item.label}</span>
                  </a>
                ) : (
                  <a
                    href={`#${item.id}`}
                    className="mt-3.5 block py-1 text-[13px] font-bold text-ink first:mt-0 hover:text-brand"
                  >
                    {item.label}
                  </a>
                )}
              </li>
            ))}
          </ul>
        </nav>

        <div className="min-w-0 flex-1">
          <section id="overview" className="scroll-mt-20">
            <h1 className="font-display text-2xl font-bold text-ink">
              The Marechal API
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              A deterministic file-search API. You send a question, you get back chunks
              with scores and source metadata; generating a written answer is a layer on
              top that you can switch off. Retrieval is the product — it is testable,
              and the same query returns the same chunks.
            </p>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              This documents the <strong className="text-ink">data plane</strong>, which
              is what your server talks to. The Studio you are reading this in uses a
              different plane with a different credential; you never need it.
            </p>

            <CodeBlock label="Base URL" code={`${BASE}/api/v1`} />
          </section>

          <section id="authentication" className="scroll-mt-20 pt-10">
            <h2 className="font-display text-xl font-bold text-ink">Authentication</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Every request carries an API key as a bearer token.
            </p>
            <CodeBlock
              label="http"
              language="http"
              code={`Authorization: Bearer mar_prod_vZlS8kQ2xN7pR4tW9mB3`}
            />

            <h3 className="mt-6 font-display text-base font-bold text-ink">
              The key determines the tenant. Completely.
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              A key is bound at creation to exactly one organization and one
              environment, and its shape is{" "}
              <code className="font-mono text-xs text-ink">
                {"{brand}_{env}_{secret}"}
              </code>
              . So there is <strong className="text-ink">no organization in the URL</strong>{" "}
              and <strong className="text-ink">no environment parameter anywhere</strong>.
              A production key reaches production and nothing else; the same request
              with a staging key hits the staging copy of that collection.
            </p>
            <Note>
              The middle segment is a human convenience for spotting a key pasted into
              the wrong config. It is <strong>not trusted</strong> — tenancy comes from
              a hashed lookup, and a forged prefix fails the compare. To act on two
              environments, use two keys; there is no request that spans them, which is
              what makes it impossible for a misconfigured client to write staging data
              into production.
            </Note>
            <Note tone="warn">
              Keys are shown <strong>exactly once</strong>, at creation, and stored only
              as a SHA-256 hash. There is no way to recover one —{" "}
              <Link href="/api-keys" className="font-semibold underline">
                rotate it
              </Link>{" "}
              instead.
            </Note>
          </section>

          <section id="scopes" className="scroll-mt-20 pt-10">
            <h2 className="font-display text-xl font-bold text-ink">Scopes</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Each key carries a set of scopes, chosen at creation.{" "}
              <strong className="text-ink">Scopes cannot be edited</strong> — changing
              what a deployed credential can do without its holder knowing is how
              outages happen. Rotate the key instead.
            </p>
            <Params
              columns={["Scope", "Default"]}
              rows={[
                {
                  name: "query",
                  type: "default",
                  description:
                    "Run queries; list and read collections, documents and jobs.",
                },
                {
                  name: "index",
                  type: "default",
                  description:
                    "Upload documents and trigger indexing. Additive — it cannot remove anything.",
                },
                {
                  name: "manage",
                  type: "opt-in",
                  description:
                    "Create, update and delete collections, and delete documents. Off by default: it is the only scope that can destroy data.",
                },
              ]}
            />
            <Note>
              Reading falls under <code>query</code> rather than a separate read scope —
              a key that can query a collection already knows it exists, so withholding{" "}
              <code>GET /collections</code> from it protects nothing. A request whose key
              lacks the required scope is a 403 <code>permission_denied</code>.
            </Note>
          </section>

          <section id="quickstart" className="scroll-mt-20 pt-10">
            <h2 className="font-display text-xl font-bold text-ink">Quickstart</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Create a collection, ingest a file, and ask a question. Mint a key on the{" "}
              <Link href="/api-keys" className="font-semibold text-brand underline">
                API keys page
              </Link>{" "}
              first — this needs <code>manage</code> as well as the defaults.
            </p>
            <CodeTabs
              curl={`export MARECHAL_API_KEY='mar_dev_…'
export API='${BASE}/api/v1'
AUTH="Authorization: Bearer $MARECHAL_API_KEY"

curl -X PUT "$API/collections/handbook" -H "$AUTH" \\
  -H 'Content-Type: application/json' -d '{"title": "Employee handbook"}'

DOC=$(curl -s -X POST "$API/collections/handbook/documents" -H "$AUTH" \\
  -F 'file=@handbook.pdf' -F 'processing_type=basic' | jq -r .id)

curl -X POST "$API/collections/handbook/documents/$DOC/index" -H "$AUTH"

until [ "$(curl -s "$API/collections/handbook/documents/$DOC" -H "$AUTH" \\
  | jq -r .status)" = "done" ]; do sleep 2; done

curl -X POST "$API/collections/handbook/query" -H "$AUTH" \\
  -H 'Content-Type: application/json' \\
  -d '{"question": "How much parental leave do I get?"}'`}
              python={`import os
import time

import httpx

client = httpx.Client(
    base_url="${BASE}/api/v1",
    headers={"Authorization": f"Bearer {os.environ['MARECHAL_API_KEY']}"},
    timeout=60.0,
)

client.put("/collections/handbook", json={"title": "Employee handbook"})

with open("handbook.pdf", "rb") as handle:
    document = client.post(
        "/collections/handbook/documents",
        files={"file": ("handbook.pdf", handle, "application/pdf")},
        data={"processing_type": "basic"},
    ).json()

client.post(f"/collections/handbook/documents/{document['id']}/index")

while document["status"] not in ("done", "failed"):
    time.sleep(2)
    document = client.get(
        f"/collections/handbook/documents/{document['id']}"
    ).json()

if document["status"] == "failed":
    raise RuntimeError(document["error_reason"])

result = client.post(
    "/collections/handbook/query",
    json={"question": "How much parental leave do I get?"},
).json()
print(result["answer"] if not result["refused"] else "Not covered.")`}
              typescript={`const API = "${BASE}/api/v1";
const auth = { Authorization: \`Bearer \${process.env.MARECHAL_API_KEY}\` };
const json = { ...auth, "Content-Type": "application/json" };

await fetch(\`\${API}/collections/handbook\`, {
  method: "PUT",
  headers: json,
  body: JSON.stringify({ title: "Employee handbook" }),
});

const form = new FormData();
form.set("file", await openAsBlob("handbook.pdf"), "handbook.pdf");
form.set("processing_type", "basic");
let document = await fetch(\`\${API}/collections/handbook/documents\`, {
  method: "POST",
  headers: auth,
  body: form,
}).then((r) => r.json());

await fetch(
  \`\${API}/collections/handbook/documents/\${document.id}/index\`,
  { method: "POST", headers: auth },
);

while (document.status !== "done" && document.status !== "failed") {
  await new Promise((resolve) => setTimeout(resolve, 2000));
  document = await fetch(
    \`\${API}/collections/handbook/documents/\${document.id}\`,
    { headers: auth },
  ).then((r) => r.json());
}
if (document.status === "failed") throw new Error(document.error_reason);

const result = await fetch(\`\${API}/collections/handbook/query\`, {
  method: "POST",
  headers: json,
  body: JSON.stringify({ question: "How much parental leave do I get?" }),
}).then((r) => r.json());
console.log(result.refused ? "Not covered." : result.answer);`}
            />
            <Note>
              Prefer to try it without writing any code?{" "}
              <Link
                href="/playground"
                className="inline-flex items-center gap-1 font-semibold text-brand underline"
              >
                <FlaskConical className="h-3 w-3" />
                The Playground
              </Link>{" "}
              runs these same calls on a key you paste, and shows the exact curl for
              whatever you have filled in.
            </Note>
          </section>

          <section id="errors" className="scroll-mt-20 pt-10">
            <h2 className="font-display text-xl font-bold text-ink">Errors</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Every error, on every endpoint, has the same body. One handler covers all
              of them.
            </p>
            <CodeBlock
              label="error"
              language="json"
              code={`{
  "error": {
    "code": "not_found",
    "message": "no collection named 'contracts' in production"
  }
}`}
            />
            <Note>
              <code>code</code> is stable and machine-readable —{" "}
              <strong>branch on it</strong>. <code>message</code> is for humans and may
              be reworded at any time without that counting as a breaking change.
            </Note>
            <Params rows={ERRORS} columns={["Code", "Status"]} />
          </section>

          <section id="idempotency" className="scroll-mt-20 pt-10">
            <h2 className="font-display text-xl font-bold text-ink">Idempotency</h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Two endpoints accept an <code>Idempotency-Key</code> header, and both can
              spend money: <a href="#run-query" className="text-brand underline">query</a>{" "}
              and{" "}
              <a href="#index-document" className="text-brand underline">
                index
              </a>
              . Send any value you generate — a UUID is the obvious choice. A retry
              carrying the same value replays the first response instead of doing the
              work again. Records expire after 24 hours.
            </p>
            <CodeBlock
              label="http"
              language="http"
              code={`Idempotency-Key: 8f14e45f-ea6c-4c1e-9f2b-1d3a5b7c9e01`}
            />
            <Note>
              <strong>It is optional.</strong> Sending no header behaves exactly as it
              always has. Upload does not accept it and does not need it — content hash
              is already the anchor, so re-uploading identical bytes returns the existing
              document. <code>PUT /collections</code> is idempotent by construction.
            </Note>
            <Params
              columns={["Code", "Status"]}
              rows={[
                {
                  name: "idempotency_key_reuse",
                  type: "422",
                  description:
                    "Same key, different request. One retry token used for two operations is a bug, and answering it with the other operation's response would hide it.",
                },
                {
                  name: "idempotency_unsupported",
                  type: "422",
                  description: "The header was sent on a request not authenticated by an API key.",
                },
                {
                  name: "idempotency_in_progress",
                  type: "409",
                  description: "A request with this key is still running. Wait and retry.",
                },
              ]}
            />
            <Note tone="warn">
              <strong>A failed request does not consume its key.</strong> Only a
              response that was actually returned is stored, and it is stored in the
              same transaction as the work — so a request that errored rolled both back.
              That is deliberate: a 502 is precisely the case you should retry, and
              caching it would poison the key for 24 hours.
            </Note>
            <Note>
              What counts as &ldquo;the same request&rdquo; is method, path, query string
              and the raw body — all four. So <code>…/index</code> and{" "}
              <code>…/index?force=true</code> are different requests even under one key.
              The body is compared as the bytes you sent, so a client that reformats its
              JSON between attempts gets a 422 rather than a replay.
            </Note>
          </section>

          <div className="pt-10">
            <Reference base={BASE} />
          </div>

          <section id="not-yet" className="scroll-mt-20 border-t border-line pt-10">
            <h2 className="font-display text-xl font-bold text-ink">
              Not available yet
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Named rather than quietly omitted, so you can plan around them.
            </p>
            <Params
              columns={["Feature", "Status"]}
              rows={[
                {
                  name: "Rate limits",
                  type: "—",
                  description: "Not enforced. No headers, no 429.",
                },
                {
                  name: "Batch ingestion",
                  type: "—",
                  description:
                    "One file per request, so every job has exactly one item. The job shape is already the batch shape.",
                },
                {
                  name: "Remote sources",
                  type: "—",
                  description:
                    "No S3, GCS, Azure or URL ingestion. Direct upload is the only path in.",
                },
                {
                  name: "Webhooks",
                  type: "—",
                  description: "Ingestion completion is poll-only.",
                },
                {
                  name: "Request ids",
                  type: "—",
                  description:
                    "No X-Request-Id on responses, so there is nothing to quote in a support ticket yet.",
                },
                {
                  name: "Streaming answers",
                  type: "—",
                  description: "A query answers in a single response.",
                },
              ]}
            />
            <p className="mt-6 flex items-center gap-2 text-sm text-muted">
              <KeyRound className="h-4 w-4 text-brand" />
              Ready to start?{" "}
              <Link href="/api-keys" className="font-semibold text-brand underline">
                Mint a key
              </Link>
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}

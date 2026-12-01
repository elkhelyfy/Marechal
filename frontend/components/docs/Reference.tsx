import { CodeBlock } from "./CodeBlock";
import { CodeTabs } from "./CodeTabs";
import { Detail, Endpoint, Note, Params } from "./Endpoint";

export function Reference({ base }: { base: string }) {
  return (
    <>
      <h2
        id="setup"
        className="scroll-mt-20 pt-4 font-display text-xl font-bold text-ink"
      >
        Client setup
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-muted">
        The snippets below assume this, so each one shows only the call it is about.
        The key comes from the environment in all three — never a literal in source.
      </p>
      <CodeTabs
        curl={`export MARECHAL_API_KEY='mar_dev_…'
export API='${base}/api/v1'`}
        python={`import os
import httpx

client = httpx.Client(
    base_url="${base}/api/v1",
    headers={"Authorization": f"Bearer {os.environ['MARECHAL_API_KEY']}"},
    timeout=60.0,
)`}
        typescript={`const API = "${base}/api/v1";

async function call(path: string, init: RequestInit = {}) {
  const response = await fetch(\`\${API}\${path}\`, {
    ...init,
    headers: {
      Authorization: \`Bearer \${process.env.MARECHAL_API_KEY}\`,
      ...init.headers,
    },
  });
  if (!response.ok) {
    const { error } = await response.json();
    throw new Error(\`\${error.code}: \${error.message}\`);
  }
  return response.status === 204 ? null : response.json();
}`}
      />

      <h2
        id="collections"
        className="scroll-mt-20 border-t border-line pt-10 font-display text-xl font-bold text-ink"
      >
        Collections
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-muted">
        A collection is the addressable unit of retrieval. Its{" "}
        <code className="font-mono text-xs text-ink">name</code> is the API contract —
        you hard-code it in URLs — and it is immutable once created. The editable
        human label is <code className="font-mono text-xs text-ink">title</code>.
      </p>

      <Endpoint
        id="put-collection"
        method="PUT"
        path="/collections/{name}"
        scope="manage"
        summary={
          <>
            Create the collection, or return the one already there. Safe to call on
            every deploy — which is the point of it being a <code>PUT</code>.
          </>
        }
      >
        <Detail title="Path parameter">
          <Params
            rows={[
              {
                name: "name",
                type: "string",
                description: (
                  <>
                    Lowercase slug matching{" "}
                    <code className="font-mono">^[a-z0-9][a-z0-9_-]{"{0,62}"}$</code>.
                    Immutable — the database rejects a rename, so this is the permanent
                    identifier. A name that fails the pattern is a 422.
                  </>
                ),
              },
            ]}
          />
        </Detail>

        <Detail title="Body">
          <Params
            rows={[
              {
                name: "title",
                type: "string | null",
                description: "Optional display name, up to 200 characters.",
              },
              {
                name: "description",
                type: "string | null",
                description: "Optional, up to 2000 characters.",
              },
            ]}
          />
          <p className="mt-2">
            An empty body <code className="font-mono text-xs">{"{}"}</code> is valid.
          </p>
        </Detail>

        <CodeTabs
          curl={`curl -X PUT "$API/collections/contracts" \\
  -H "Authorization: Bearer $MARECHAL_API_KEY" \\
  -H 'Content-Type: application/json' \\
  -d '{"title": "Signed contracts"}'`}
          python={`response = client.put(
    "/collections/contracts",
    json={"title": "Signed contracts"},
)
response.raise_for_status()

collection = response.json()
created = response.status_code == 201`}
          typescript={`const response = await fetch(\`\${API}/collections/contracts\`, {
  method: "PUT",
  headers: {
    Authorization: \`Bearer \${process.env.MARECHAL_API_KEY}\`,
    "Content-Type": "application/json",
  },
  body: JSON.stringify({ title: "Signed contracts" }),
});

const collection = await response.json();
const created = response.status === 201;`}
        />

        <Detail title="Response — 201 Created / 200 OK">
          <p>
            <strong className="text-ink">201</strong> when it was created,{" "}
            <strong className="text-ink">200</strong> when it already existed. The body
            is identical either way, so a client that does not care can ignore the
            difference.
          </p>
          <CodeBlock
            label="200 OK"
            language="json"
            code={`{
  "id": "018f2c1e-4a7b-7c3d-9e1f-2a3b4c5d6e7f",
  "name": "contracts",
  "title": "Signed contracts",
  "description": null,
  "parser_id": null,
  "document_count": 0,
  "created_at": "2026-08-14T09:31:22.104Z"
}`}
          />
        </Detail>

        <Note tone="warn">
          <strong>On 200, your body is ignored.</strong> `title` and `description` are
          applied only when the collection is created. That asymmetry is what makes the
          call safe to repeat — otherwise a stale deploy script would silently revert a
          title someone edited in the Studio. Use <code>PATCH</code> to change an
          existing collection.
        </Note>
      </Endpoint>

      <Endpoint
        id="list-collections"
        method="GET"
        path="/collections"
        scope="query"
        summary="Every collection in this key's environment, newest first, with document counts."
      >
        <Note>
          Unpaginated. Collections are curated by hand and number in the tens;
          documents are ingested in bulk and are the resource that takes a cursor.
        </Note>
      </Endpoint>

      <Endpoint
        id="get-collection"
        method="GET"
        path="/collections/{name}"
        scope="query"
        summary="One collection, same shape as above."
      >
        <Note tone="warn">
          <strong>404 means &ldquo;not in this key&rsquo;s environment.&rdquo;</strong> A
          collection that exists in staging is a 404 to a production key, and that is
          the correct answer rather than a 403 — telling a production credential that a
          staging resource exists is itself a leak.
        </Note>
      </Endpoint>

      <Endpoint
        id="patch-collection"
        method="PATCH"
        path="/collections/{name}"
        scope="manage"
        summary={
          <>
            Update <code>title</code> and/or <code>description</code>.{" "}
            <code>name</code> cannot be changed.
          </>
        }
      >
        <Note>
          An omitted field is left alone; an explicit <code>null</code> clears it. The
          two are distinguished — <code className="font-mono">{'{"title": null}'}</code>{" "}
          clears the title, <code className="font-mono">{"{}"}</code> changes nothing.
        </Note>
      </Endpoint>

      <Endpoint
        id="delete-collection"
        method="DELETE"
        path="/collections/{name}"
        scope="manage"
        summary="Soft-delete the collection and its documents, and clear the search indexes. Returns 204."
      >
        <Note tone="warn">
          The row is retained with a deletion timestamp so the operation is auditable,
          but <strong>it is not reversible through the API</strong>. This is the only
          call here that destroys retrievable data, and the reason{" "}
          <code>manage</code> is opt-in.
        </Note>
      </Endpoint>

      <h2
        id="documents"
        className="scroll-mt-20 border-t border-line pt-10 font-display text-xl font-bold text-ink"
      >
        Documents
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-muted">
        Ingestion is two calls, not one: upload stores the bytes, and index queues the
        work. They are separate because the upload&rsquo;s transaction commits after
        its response is sent — a job queued inside it could be picked up before the
        document row was visible to the worker.
      </p>

      <Endpoint
        id="upload-document"
        method="POST"
        path="/collections/{name}/documents"
        scope="index"
        summary={
          <>
            Store one file and record it as <code>pending</code>. Sent as{" "}
            <code>multipart/form-data</code>, because the request carries file bytes.
          </>
        }
      >
        <Detail title="Form fields">
          <Params
            rows={[
              {
                name: "file",
                type: "file",
                description: "Required. PDF, DOCX, PPTX, XLSX, CSV, TXT, MD or HTML.",
              },
              {
                name: "processing_type",
                type: '"basic" | "advanced"',
                description: (
                  <>
                    <strong className="text-ink">Required, and never defaulted.</strong>{" "}
                    It decides how much an ingest is allowed to spend, and a default
                    would spend it without anyone choosing. Omitting it is a 422.
                  </>
                ),
              },
              {
                name: "metadata",
                type: "string (JSON)",
                description:
                  "Optional JSON object, stored verbatim and returned on reads. Not interpreted. An array or scalar is rejected.",
              },
            ]}
          />
        </Detail>

        <CodeTabs
          curl={`curl -X POST "$API/collections/contracts/documents" \\
  -H "Authorization: Bearer $MARECHAL_API_KEY" \\
  -F 'file=@msa-2026.pdf' \\
  -F 'processing_type=advanced' \\
  -F 'metadata={"counterparty":"Initech","year":2026}'`}
          python={`import json

with open("msa-2026.pdf", "rb") as handle:
    response = client.post(
        "/collections/contracts/documents",
        files={"file": ("msa-2026.pdf", handle, "application/pdf")},
        data={
            "processing_type": "advanced",
            "metadata": json.dumps({"counterparty": "Initech", "year": 2026}),
        },
    )

document = response.json()`}
          typescript={`import { openAsBlob } from "node:fs";

const form = new FormData();
form.set("file", await openAsBlob("msa-2026.pdf"), "msa-2026.pdf");
form.set("processing_type", "advanced");
form.set("metadata", JSON.stringify({ counterparty: "Initech", year: 2026 }));

const document = await call("/collections/contracts/documents", {
  method: "POST",
  body: form,
});`}
        />

        <Detail title="Response — 201 Created / 200 OK">
          <p>
            <strong className="text-ink">201</strong> for a new document.{" "}
            <strong className="text-ink">200</strong> when a file with identical bytes
            is already in this collection — the upload is then a no-op returning the
            existing row. Content hash is the idempotency anchor, so a client retrying
            after a timeout does not create a duplicate.
          </p>
        </Detail>

        <Note>
          <strong>Upload does not index.</strong> The document lands as{" "}
          <code>pending</code> and is not searchable until you call the index endpoint.
          413 over the upload limit, 415 for a file type no parser can read.
        </Note>
      </Endpoint>

      <Endpoint
        id="index-document"
        method="POST"
        path="/collections/{name}/documents/{document_id}/index"
        scope="index"
        summary="Queue the document for parsing, chunking, embedding and indexing. Returns 202 immediately."
      >
        <Detail title="Query parameters">
          <Params
            rows={[
              {
                name: "force",
                type: "boolean",
                description: (
                  <>
                    Default <code>false</code>. Re-index a document that is already{" "}
                    <code>done</code>. Costs real money in embedding calls, so it is
                    opt-in rather than something a retried request does by accident.
                  </>
                ),
              },
            ]}
          />
        </Detail>

        <CodeTabs
          curl={`curl -X POST "$API/collections/contracts/documents/$DOC/index" \\
  -H "Authorization: Bearer $MARECHAL_API_KEY" \\
  -H "Idempotency-Key: $(uuidgen)"`}
          python={`import uuid

response = client.post(
    f"/collections/contracts/documents/{document['id']}/index",
    headers={"Idempotency-Key": str(uuid.uuid4())},
)
job_id = response.json()["job_id"]`}
          typescript={`const queued = await call(
  \`/collections/contracts/documents/\${document.id}/index\`,
  { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() } },
);
const jobId = queued.job_id;`}
        />

        <Detail title="Response — 202 Accepted">
          <p>
            The document row with <code>status: &quot;queued&quot;</code>, plus one
            added field:
          </p>
          <CodeBlock
            label="202 Accepted"
            language="json"
            code={`{
  "id": "018f2c20-8b31-7f42-a0c9-5d6e7f8a9b0c",
  "status": "queued",
  "job_id": "018f2c22-9c40-7a11-b3e2-6f7a8b9c0d1e",
  "…": "…"
}`}
          />
          <p className="mt-2">
            Follow it either way: poll the document, or poll{" "}
            <code>GET /jobs/{"{job_id}"}</code>. For one file they say the same thing.
          </p>
        </Detail>

        <Detail title="Status machine">
          <CodeBlock
            label="document.status"
            code={`pending → queued → parsing → chunking → embedding → indexing → done
                                                              ↘ failed`}
          />
          <p className="mt-2">
            <code>done</code> and <code>failed</code> are terminal. On{" "}
            <code>failed</code>, <code>error_reason</code> says why.
          </p>
          <p className="mt-2">
            <strong>
              A <code>done</code> document can also carry an{" "}
              <code>error_reason</code>.
            </strong>{" "}
            That means it indexed <em>lossily</em>: it is searchable, and some pages
            could not be read — a scan the OCR rung failed on, or pages dropped
            because <code>processing_type</code> was <code>basic</code>. The reason
            names the page numbers. Treat{" "}
            <code>status === &quot;done&quot; &amp;&amp; error_reason !== null</code>{" "}
            as a third outcome rather than as a failure, or you will report a
            partially-indexed document as either fine or broken, and it is neither.
          </p>
        </Detail>

        <Note tone="warn">
          <strong>409 twice, for different reasons.</strong>{" "}
          <code>already_indexed</code> means the document is <code>done</code> and you
          did not pass <code>force</code>. <code>index_in_flight</code> means an ingest
          is already moving, and no value of <code>force</code> overrides it — there is
          no way to queue the same document twice. Send an{" "}
          <code>Idempotency-Key</code> and a retry replays the original 202 instead,{" "}
          <code>job_id</code> and all.
        </Note>
      </Endpoint>

      <Endpoint
        id="list-documents"
        method="GET"
        path="/collections/{name}/documents"
        scope="query"
        summary="A page of documents, newest first."
      >
        <Detail title="Query parameters">
          <Params
            rows={[
              {
                name: "cursor",
                type: "uuid",
                description: (
                  <>
                    <code>next_cursor</code> from the previous page. Omit for the first.
                  </>
                ),
              },
              {
                name: "limit",
                type: "integer",
                description: "Page size. Default 50, maximum 200.",
              },
            ]}
          />
        </Detail>
        <Note>
          Keyset, not offset. Ids are uuid7 and sort chronologically, so a cursor stays
          correct while documents are added underneath it — where an offset boundary
          shifts by one on every concurrent upload and rows get shown twice or skipped.{" "}
          <code>next_cursor</code> is <code>null</code> on the last page.
        </Note>
      </Endpoint>

      <Endpoint
        id="get-document"
        method="GET"
        path="/collections/{name}/documents/{document_id}"
        scope="query"
        summary="One document's metadata and ingest status. This is the poll target after indexing."
      >
        <Note>
          A document id from a <em>different</em> collection is a 404, not a successful
          read. The nesting is what makes that check possible.
        </Note>
      </Endpoint>

      <Endpoint
        id="download-document"
        method="GET"
        path="/collections/{name}/documents/{document_id}/download"
        scope="query"
        summary="A short-lived signed URL for the original bytes. The API never proxies them."
      >
        <CodeBlock
          label="200 OK"
          language="json"
          code={`{
  "url": "https://storage.marechal.dev/…?X-Amz-Signature=…",
  "expires_at": "2026-08-14T10:33:01.882Z",
  "filename": "msa-2026.pdf"
}`}
        />
        <Note>
          Returned as a body rather than a redirect so the expiry is visible — a client
          that cached a redirect target would discover the signature had died as an
          opaque 403 from storage. Use the URL and discard it; it is a bearer credential
          for that one object.
        </Note>
      </Endpoint>

      <Endpoint
        id="delete-document"
        method="DELETE"
        path="/collections/{name}/documents/{document_id}"
        scope="manage"
        summary="Soft-delete one document and clear it from the search indexes. Returns 204."
      >
        <Note>
          The delete frees the file&rsquo;s content hash, so the same bytes can be
          uploaded again afterwards. Without that, deleting a file would permanently
          poison it against re-upload.
        </Note>
      </Endpoint>

      <h2
        id="query"
        className="scroll-mt-20 border-t border-line pt-10 font-display text-xl font-bold text-ink"
      >
        Query
      </h2>

      <Endpoint
        id="run-query"
        method="POST"
        path="/collections/{name}/query"
        scope="query"
        summary="Retrieve from the collection and, by default, generate a grounded answer with citations. The endpoint most integrations spend all their time in."
      >
        <Detail title="Body">
          <Params
            rows={[
              {
                name: "question",
                type: "string",
                description:
                  "Required, 1–4000 characters. Whitespace-only is rejected: it embeds to a meaningless vector and retrieves at random, which looks like broken retrieval rather than a bad request.",
              },
              {
                name: "top_k",
                type: "integer | null",
                description:
                  "1–50. How many chunks ground the answer. Defaults to the server's rerank depth.",
              },
              {
                name: "generate",
                type: "boolean",
                description: (
                  <>
                    Default <code>true</code>. When <code>false</code>, retrieve and
                    return sources without calling a generation model — free, fast, and
                    the mode to use while tuning retrieval.
                  </>
                ),
              },
              {
                name: "document_id",
                type: "uuid | null",
                description: "Restrict retrieval to a single document in this collection.",
              },
              {
                name: "dense_weight",
                type: "number | null",
                description: (
                  <>
                    0–10, defaults to <code>HYBRID_DENSE_WEIGHT</code>. How much the
                    vector half of the hybrid search counts against{" "}
                    <code>lexical_weight</code>. These weight the <em>rank</em>{" "}
                    contribution, not the score — only the ratio matters, so{" "}
                    <code>1/2</code> and <code>0.5/1</code> rank identically.
                  </>
                ),
              },
              {
                name: "lexical_weight",
                type: "number | null",
                description: (
                  <>
                    0–10, defaults to <code>HYBRID_LEXICAL_WEIGHT</code>. Raise it for
                    corpora where the exact word <em>is</em> the answer — API
                    references, code, contracts with defined terms. Lower it for prose,
                    where a question and the passage answering it rarely share
                    vocabulary. <code>0</code> removes a half&rsquo;s influence while
                    still reporting the ranks it found; both cannot be 0.
                  </>
                ),
              },
              {
                name: "use_cache",
                type: "boolean",
                description: (
                  <>
                    Default <code>true</code>. Set <code>false</code> when comparing
                    retrieval settings, since a cache hit would hide the change. The
                    weights are part of the cache key, so changing them alone is
                    already observable without this.
                  </>
                ),
              },
            ]}
          />
        </Detail>

        <CodeTabs
          curl={`curl -X POST "$API/collections/contracts/query" \\
  -H "Authorization: Bearer $MARECHAL_API_KEY" \\
  -H 'Content-Type: application/json' \\
  -H "Idempotency-Key: $(uuidgen)" \\
  -d '{"question": "What is the termination notice period?", "top_k": 8}'`}
          python={`import uuid

response = client.post(
    "/collections/contracts/query",
    json={"question": "What is the termination notice period?", "top_k": 8},
    headers={"Idempotency-Key": str(uuid.uuid4())},
)
result = response.json()

if result["refused"]:
    print("The documents do not cover that.")
else:
    print(result["answer"])
    for citation in result["citations"]:
        print(f"  [{citation['position']}] {citation['filename']}")`}
          typescript={`const result = await call("/collections/contracts/query", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "Idempotency-Key": crypto.randomUUID(),
  },
  body: JSON.stringify({
    question: "What is the termination notice period?",
    top_k: 8,
  }),
});

if (result.refused) {
  console.log("The documents do not cover that.");
} else {
  console.log(result.answer);
  for (const c of result.citations) {
    console.log(\`  [\${c.position}] \${c.filename}\`);
  }
}`}
        />

        <Detail title="Response — 200 OK">
          <CodeBlock
            label="200 OK"
            language="json"
            code={`{
  "question": "What is the termination notice period?",
  "answer": "Either party may terminate on 60 days' written notice [1].",
  "refused": false,
  "citations": [
    { "position": 1, "chunk_id": "…", "document_id": "…",
      "filename": "msa-2026.pdf", "page_number": 12 }
  ],
  "sources": [
    { "position": 1, "chunk_id": "…", "text": "12.1 Termination…",
      "score": 0.0317, "dense_rank": 1, "lexical_rank": 3, "cited": true }
  ],
  "model": "…",
  "latency_ms": 1841,
  "cached": false
}`}
          />
        </Detail>

        <Detail title="Reading the response">
          <Params
            rows={[
              {
                name: "answer",
                type: "string | null",
                description: (
                  <>
                    The generated answer, with <code>[n]</code> markers matching{" "}
                    <code>citations[].position</code>. <code>null</code> when the request
                    set <code>generate: false</code>.
                  </>
                ),
              },
              {
                name: "refused",
                type: "boolean",
                description: (
                  <>
                    <strong className="text-ink">Check this before showing an answer.</strong>{" "}
                    True when the documents did not support one.
                  </>
                ),
              },
              {
                name: "citations",
                type: "array",
                description: "Only the sources the answer actually referenced. Render these as footnotes.",
              },
              {
                name: "sources",
                type: "array",
                description: "Every chunk that reached the generator, cited or not.",
              },
              {
                name: "score",
                type: "number",
                description:
                  "Fused RRF score. Comparable within one response only — not across responses, and not a confidence value.",
              },
              {
                name: "dense_rank",
                type: "integer | null",
                description: "Rank in the vector search, or null if it was not found there.",
              },
              {
                name: "lexical_rank",
                type: "integer | null",
                description: "Rank in the keyword search, or null.",
              },
            ]}
          />
        </Detail>

        <Note tone="warn">
          <strong>A refusal is not an error.</strong> It is a 200 with{" "}
          <code>refused: true</code> and an answer explaining that the documents do not
          cover the question. Treating it as a failure means retrying a request that
          will refuse again for the same correct reason. A collection with nothing
          indexed yet refuses rather than 404s — a document still in the queue is not a
          client mistake.
        </Note>

        <Note>
          <strong>Why uncited sources come back.</strong> It is the only way to tell a
          retrieval failure from a generation failure. If the answer is wrong and the
          right passage is missing from <code>sources</code>, retrieval missed it — tune
          chunking or <code>top_k</code>. If the passage <em>is</em> there with{" "}
          <code>cited: false</code>, retrieval worked and generation ignored it. Those
          two have opposite fixes.
        </Note>
      </Endpoint>

      <Endpoint
        id="search-files"
        method="POST"
        path="/collections/{name}/search"
        scope="query"
        summary={
          <>
            File-content search without generation:{" "}
            <strong className="text-ink">which files</strong> contain a word or
            sentence, on which pages, with excerpts around each match. Where{" "}
            <code>/query</code> answers a question, this points at the evidence —
            one result per file, not per chunk.
          </>
        }
      >
        <Detail title="Body">
          <Params
            rows={[
              {
                name: "query",
                type: "string",
                description: "Required. A word or a sentence to find.",
              },
              {
                name: "mode",
                type: '"lexical" | "semantic" | "hybrid"',
                description: (
                  <>
                    Default <code>hybrid</code>. Only <code>lexical</code>{" "}
                    responses carry <code>&lt;em&gt;</code> highlight markers inside{" "}
                    <code>snippets</code>.
                  </>
                ),
              },
              {
                name: "document_id",
                type: "uuid | null",
                description: "Restrict the search to a single file.",
              },
              {
                name: "chunk_type / mime_type / top_k",
                type: "optional",
                description:
                  "Optional narrowings by chunk kind, source format, or hit count.",
              },
            ]}
          />
        </Detail>

        <CodeBlock
          label="200 OK"
          language="json"
          code={`{
  "query": "termination notice period",
  "mode": "hybrid",
  "total_hits": 9,
  "total_documents": 3,
  "latency_ms": 142,
  "results": [
    {
      "document_id": "018f2c20-8b31-7f42-a0c9-5d6e7f8a9b0c",
      "filename": "msa-2026.pdf",
      "mime_type": "application/pdf",
      "download_url": "https://storage.marechal.dev/…?X-Amz-Signature=…",
      "matched_chunks": 4,
      "pages": [12, 13, 47],
      "score": 0.0317,
      "snippets": ["…written notice within <em>sixty (60) days</em> of…"]
    }
  ],
  "facets": null
}`}
        />

        <Note tone="warn">
          <strong>
            <code>download_url</code> expires.
          </strong>{" "}
          It is presigned for that one response — render it as a link and let it go;
          a cached one fails later as an opaque 403 from storage. And the{" "}
          <code>&lt;em&gt;</code> tags in snippets are highlight markers to render,
          not markup to trust: escape everything around them.
        </Note>

        <Note>
          An empty <code>results</code> is a successful answer — no file contains
          the query — not an error. This route lives on the Studio&rsquo;s
          management plane (<code>POST /v1/collections/&#123;name&#125;/search?env=…</code>,
          session token, required <code>env</code>) rather than under an API key.
        </Note>
      </Endpoint>

      <Endpoint
        id="query-stream"
        method="POST"
        path="/collections/{name}/query/stream"
        scope="query"
        summary={
          <>
            The grounded answer from <code>/query</code>, token by token over
            server-sent events. Retrieval runs first and identically; only{" "}
            <strong className="text-ink">generation streams</strong> — so sources
            arrive while the model is still thinking.
          </>
        }
      >
        <Detail title="Body">
          <p className="text-sm text-muted">
            Identical to <code>/query</code>, with two fields ignored: streaming
            always generates, and always writes (and reads) the shared answer
            cache.
          </p>
        </Detail>

        <Detail title="Event order">
          <CodeBlock
            label="text/event-stream"
            code={`event: sources
data: {"sources": […]}

event: delta
data: {"text": "Either party"}
data: {"text": " may terminate…"}

event: done
data: { …full /query response… }

event: error
data: {"code": "upstream_error", "message": "…"}`}
          />
        </Detail>

        <Note tone="warn">
          <code>done</code> is the source of truth.
        </Note>{" "}
        <span className="text-sm text-muted">
          Citations, <code>refused</code>, <code>cached</code> and latency are only
          final there — a cache hit short-circuits to <code>done</code> alone, and a
          refusal streams the refusal sentence then <code>done</code> with{" "}
          <code>refused: true</code>. Both are successes, exactly as in{" "}
          <code>/query</code>.
        </span>
      </Endpoint>

      <h2
        id="jobs"
        className="scroll-mt-20 border-t border-line pt-10 font-display text-xl font-bold text-ink"
      >
        Jobs
      </h2>

      <Endpoint
        id="get-job"
        method="GET"
        path="/jobs/{job_id}"
        scope="query"
        summary="The job returned by the index endpoint, with a row per file."
      >
        <Detail title="Status">
          <CodeBlock
            label="job.status"
            code={`queued → running → completed | completed_with_failures | failed | cancelled`}
          />
          <p className="mt-2">The last four are terminal. Poll until you see one.</p>
        </Detail>

        <CodeBlock
          label="200 OK"
          language="json"
          code={`{
  "id": "018f2c22-9c40-7a11-b3e2-6f7a8b9c0d1e",
  "kind": "index_upload",
  "status": "completed_with_failures",
  "progress_message": "4/4 files processed, 1 partial, 1 failed",
  "files_total": 4,
  "files_indexed": 2,
  "files_partial": 1,
  "files_failed": 1,
  "items": [
    { "source_ref": "msa-2026.pdf", "status": "failed",
      "error_reason": "UnsupportedMediaType: encrypted PDF", "attempts": 2 }
  ]
}`}
        />

        <Note tone="warn">
          <strong>
            <code>completed_with_failures</code> is the state people forget.
          </strong>{" "}
          A batch where some files fail is neither a success nor a failure, and
          branching on only <code>completed</code> / <code>failed</code> loses the case.{" "}
          <code>files_indexed</code>, <code>files_partial</code> and{" "}
          <code>files_failed</code> give the split; <code>items</code> names the
          failures and says why. <code>files_partial</code> counts files that indexed
          but lost content — pages dropped by the quality gate, named on the item&rsquo;s{" "}
          <code>error_reason</code> — so it is success with losses, not failure, and it
          fires <code>completed_with_failures</code> even when nothing failed outright.
          It is computed from the item outcomes and can never be set by a caller.
        </Note>

        <Note>
          <code>files_total</code> is fixed when the job is created and never moves, so{" "}
          <code>
            (files_indexed + files_partial + files_failed) / files_total
          </code>{" "}
          is a progress fraction that only ever goes up — leaving{" "}
          <code>files_partial</code> out of the numerator would read a lossy run as
          unfinished forever. Today one ingest request carries one file, so a job has
          one item and the counters read 0/1 then 1/1 — the shape is the batch shape on
          purpose.
        </Note>
      </Endpoint>
    </>
  );
}

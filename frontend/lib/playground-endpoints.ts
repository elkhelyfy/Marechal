export type ParamKind =
  | "string"
  | "int"
  | "float"
  | "boolean"
  | "uuid"
  | "enum"
  | "file"
  | "files"
  | "uuid[]";

export type EndpointParam = {
  name: string;
  kind: ParamKind;
  required: boolean;
  description?: string;
  enumValues?: readonly string[];
  default?: string | number | boolean;
  placeholder?: string;
};

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export type KeyScope = "query" | "index" | "manage";

export type Endpoint = {
  id: string;
  method: HttpMethod;
  path: string;
  group: string;
  summary: string;
  description: string;
  scope: KeyScope;
  pathParams: EndpointParam[];
  queryParams?: EndpointParam[];
  bodyParams?: EndpointParam[];
  bodyType?: "json" | "multipart";
};

const NAME_PARAM: EndpointParam = {
  name: "name",
  kind: "string",
  required: true,
  description: "The collection's immutable slug.",
  placeholder: "my-collection",
};

const COLLECTION_NAME_PARAM: EndpointParam = {
  name: "collection_name",
  kind: "string",
  required: true,
  description: "The collection's immutable slug.",
  placeholder: "my-collection",
};

const DOCUMENT_ID_PARAM: EndpointParam = {
  name: "document_id",
  kind: "uuid",
  required: true,
  description: "The document's id.",
};

const PROCESSING_TYPE_PARAM: EndpointParam = {
  name: "processing_type",
  kind: "enum",
  required: true,
  enumValues: ["basic", "advanced"],
  description: "`basic` or `advanced`. Required — never defaulted.",
};

const TITLE_PARAM: EndpointParam = {
  name: "title",
  kind: "string",
  required: false,
  placeholder: "My collection",
};

const DESCRIPTION_PARAM: EndpointParam = {
  name: "description",
  kind: "string",
  required: false,
};

export const ENDPOINTS: readonly Endpoint[] = [
  {
    id: "collections.ensure",
    method: "PUT",
    path: "/collections/{name}",
    group: "Collections",
    summary: "Create or ensure a collection",
    description:
      "Idempotent: 201 the first time, 200 with the existing collection on every call after.",
    scope: "manage",
    pathParams: [NAME_PARAM],
    bodyParams: [TITLE_PARAM, DESCRIPTION_PARAM],
  },
  {
    id: "collections.list",
    method: "GET",
    path: "/collections",
    group: "Collections",
    summary: "List collections",
    description: "Every collection this key's environment can see.",
    scope: "query",
    pathParams: [],
  },
  {
    id: "collections.get",
    method: "GET",
    path: "/collections/{name}",
    group: "Collections",
    summary: "Get a collection",
    description: "One collection by its slug.",
    scope: "query",
    pathParams: [NAME_PARAM],
  },
  {
    id: "collections.update",
    method: "PATCH",
    path: "/collections/{name}",
    group: "Collections",
    summary: "Update a collection",
    description: "Title and description only — the name is immutable.",
    scope: "manage",
    pathParams: [NAME_PARAM],
    bodyParams: [TITLE_PARAM, DESCRIPTION_PARAM],
  },
  {
    id: "collections.delete",
    method: "DELETE",
    path: "/collections/{name}",
    group: "Collections",
    summary: "Delete a collection",
    description: "Soft-delete: recoverable for a grace period before the purge job runs.",
    scope: "manage",
    pathParams: [NAME_PARAM],
  },

  {
    id: "documents.upload",
    method: "POST",
    path: "/collections/{collection_name}/documents",
    group: "Documents",
    summary: "Upload a document",
    description:
      "Stores the file and computes its content hash. Does not index it — call Index a document next.",
    scope: "index",
    bodyType: "multipart",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      { name: "file", kind: "file", required: true, description: "The file to ingest." },
      PROCESSING_TYPE_PARAM,
      {
        name: "metadata",
        kind: "string",
        required: false,
        description: "Optional JSON object stored verbatim on the document.",
        placeholder: '{"source":"crm"}',
      },
    ],
  },
  {
    id: "documents.index",
    method: "POST",
    path: "/collections/{collection_name}/documents/{document_id}/index",
    group: "Documents",
    summary: "Index a document",
    description: "Queues the background job that parses, chunks, embeds and indexes it.",
    scope: "index",
    pathParams: [COLLECTION_NAME_PARAM, DOCUMENT_ID_PARAM],
    queryParams: [
      {
        name: "force",
        kind: "boolean",
        required: false,
        default: false,
        description: "Re-index a document that is already `done`. Costs embedding calls.",
      },
    ],
  },
  {
    id: "documents.uploadBatch",
    method: "POST",
    path: "/collections/{collection_name}/documents/batch",
    group: "Documents",
    summary: "Upload documents in a batch",
    description:
      "Stores every file in parallel, then queues them as one indexing job. Per-file failures are reported in `refused` and never sink their siblings.",
    scope: "index",
    bodyType: "multipart",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      {
        name: "files",
        kind: "files",
        required: true,
        description: "Every file to ingest, one form part each.",
      },
      { ...PROCESSING_TYPE_PARAM, description: "`basic` or `advanced`. Applied to every file." },
      {
        name: "metadata",
        kind: "string",
        required: false,
        description: "Optional JSON object stored verbatim on every created document.",
      },
    ],
  },
  {
    id: "documents.indexBatch",
    method: "POST",
    path: "/collections/{collection_name}/documents/index-batch",
    group: "Documents",
    summary: "Index documents in a batch",
    description: "Queues indexing for documents that are already uploaded, as one job.",
    scope: "index",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      {
        name: "document_ids",
        kind: "uuid[]",
        required: true,
        description: "One or more document ids, comma-separated.",
      },
      { name: "force", kind: "boolean", required: false, default: false },
    ],
  },
  {
    id: "documents.list",
    method: "GET",
    path: "/collections/{collection_name}/documents",
    group: "Documents",
    summary: "List documents",
    description: "Paginated — pass the previous page's `next_cursor` to continue.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM],
    queryParams: [
      { name: "limit", kind: "int", required: false, description: "1–100. Defaults to 20." },
      {
        name: "cursor",
        kind: "string",
        required: false,
        description: "`next_cursor` from the previous page. Omit for the first.",
      },
    ],
  },
  {
    id: "documents.get",
    method: "GET",
    path: "/collections/{collection_name}/documents/{document_id}",
    group: "Documents",
    summary: "Get a document",
    description: "One document's metadata and status.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM, DOCUMENT_ID_PARAM],
  },
  {
    id: "documents.download",
    method: "GET",
    path: "/collections/{collection_name}/documents/{document_id}/download",
    group: "Documents",
    summary: "Download a document",
    description: "A short-lived signed URL for the original file — what makes a citation verifiable.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM, DOCUMENT_ID_PARAM],
  },
  {
    id: "documents.delete",
    method: "DELETE",
    path: "/collections/{collection_name}/documents/{document_id}",
    group: "Documents",
    summary: "Delete a document",
    description: "Soft-delete, and frees the same file to be uploaded again.",
    scope: "manage",
    pathParams: [COLLECTION_NAME_PARAM, DOCUMENT_ID_PARAM],
  },

  {
    id: "query.run",
    method: "POST",
    path: "/collections/{collection_name}/query",
    group: "Query",
    summary: "Query a collection",
    description:
      "Retrieves passages and, unless `generate` is false, a written answer with verified citations.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      {
        name: "question",
        kind: "string",
        required: true,
        placeholder: "What is our refund policy?",
      },
      { name: "top_k", kind: "int", required: false, description: "1–50. Defaults to 5." },
      { name: "generate", kind: "boolean", required: false, default: true },
      { name: "document_id", kind: "uuid", required: false },
      { name: "dense_weight", kind: "float", required: false },
      { name: "lexical_weight", kind: "float", required: false },
      { name: "image_weight", kind: "float", required: false },
      { name: "use_cache", kind: "boolean", required: false, default: true },
    ],
  },
  {
    id: "query.stream",
    method: "POST",
    path: "/collections/{collection_name}/query/stream",
    group: "Query",
    summary: "Query a collection (stream)",
    description:
      "The same query over Server-Sent Events: ready, sources, then answer deltas, then done.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      {
        name: "question",
        kind: "string",
        required: true,
        placeholder: "What is our refund policy?",
      },
      { name: "top_k", kind: "int", required: false },
      { name: "document_id", kind: "uuid", required: false },
      { name: "dense_weight", kind: "float", required: false },
      { name: "lexical_weight", kind: "float", required: false },
      { name: "image_weight", kind: "float", required: false },
    ],
  },

  {
    id: "search.run",
    method: "POST",
    path: "/collections/{collection_name}/search",
    group: "Search",
    summary: "Search inside files",
    description: "Deterministic file search — scored chunks grouped under their source document.",
    scope: "query",
    pathParams: [COLLECTION_NAME_PARAM],
    bodyParams: [
      { name: "query", kind: "string", required: true, placeholder: "termination clause" },
      {
        name: "mode",
        kind: "enum",
        required: false,
        enumValues: ["lexical", "semantic", "hybrid"],
        default: "hybrid",
      },
      {
        name: "top_k",
        kind: "int",
        required: false,
        description: "Max documents returned. Defaults to 20.",
      },
      { name: "document_id", kind: "uuid", required: false },
      {
        name: "chunk_type",
        kind: "enum",
        required: false,
        enumValues: ["text", "table", "image_caption"],
      },
      { name: "mime_type", kind: "string", required: false, placeholder: "application/pdf" },
    ],
  },

  {
    id: "jobs.get",
    method: "GET",
    path: "/jobs/{job_id}",
    group: "Jobs",
    summary: "Get a job",
    description: "Follows an ingest job — per-file status inside a batch.",
    scope: "query",
    pathParams: [{ name: "job_id", kind: "uuid", required: true }],
  },
] as const;

export const ENDPOINT_GROUPS: readonly string[] = [
  "Collections",
  "Documents",
  "Query",
  "Search",
  "Jobs",
];

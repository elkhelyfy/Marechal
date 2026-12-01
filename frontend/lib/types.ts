export type KeyScope = "query" | "index";

export interface ApiKey {
  id: string;
  name: string;
  env_id: string;
  env: EnvironmentKind;
  key_prefix: string;
  scopes: KeyScope[];
  request_count: number;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
  is_active: boolean;
}

export type MembershipRole = "owner" | "admin" | "member";

export type EnvironmentKind = "development" | "staging" | "production";

export interface User {
  id: string;
  email: string;
  name: string | null;
  must_change_password: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_at: string;
  org_id: string;
}

export interface Membership {
  org_id: string;
  role: MembershipRole;
  joined_at: string;
}

export interface Me {
  user: User;
  org_id: string;
  org_name: string;
  role: MembershipRole;
  permissions: string[];
  organizations: Membership[];
}

export interface MintedKey {
  key_id: string;
  environment: EnvironmentKind;
  key_prefix: string;
  api_key: string;
}

export interface RotatedKey {
  key_id: string;
  env: EnvironmentKind;
  key_prefix: string;
  api_key: string;
  revoked_key_id: string;
}

export interface SignupResult {
  user: User;
  org_id: string;
  org_name: string;
  tokens: TokenPair;
}

export interface Member {
  user_id: string;
  email: string;
  name: string | null;
  role: MembershipRole;
  joined_at: string;
  must_change_password: boolean;
}

export interface ProvisionedUser {
  user: User;
  role: MembershipRole;
  default_password: string | null;
}

export interface Environment {
  id: string;
  kind: EnvironmentKind;
  created_at: string;
}

export interface Collection {
  id: string;
  name: string;
  title: string | null;
  description: string | null;
  parser_id: string | null;
  document_count: number;
  created_at: string;
}

export type ChatRole = "user" | "assistant";

export interface Chat {
  id: string;
  title: string;
  collection: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessageRecord {
  id: string;
  role: ChatRole;
  content: string;
  refused: boolean;
  payload: { sources?: QuerySource[]; grounding?: number | null; model?: string | null };
  created_at: string;
}

export interface ChatDetail extends Chat {
  messages: ChatMessageRecord[];
}

export type ProcessingType = "basic" | "advanced";

export type DocumentSource = "upload" | "s3" | "gcs" | "azure" | "url";

export type DocumentStatus =
  | "pending"
  | "queued"
  | "parsing"
  | "chunking"
  | "embedding"
  | "indexing"
  | "done"
  | "failed";

export type JobStatus =
  | "queued"
  | "running"
  | "completed"
  | "completed_with_failures"
  | "failed"
  | "cancelled";

export interface CollectionDocument {
  id: string;
  collection_id: string;
  filename: string;
  mime_type: string;
  size_bytes: number | null;
  content_hash: string;
  source: DocumentSource;
  processing_type: ProcessingType;
  status: DocumentStatus;
  error_reason: string | null;
  page_count: number | null;
  custom_metadata: Record<string, unknown>;
  created_at: string;
  indexed_at: string | null;
}

export interface DocumentPage {
  documents: CollectionDocument[];
  next_cursor: string | null;
}

export interface DocumentDownload {
  url: string;
  expires_at: string;
  filename: string;
}

export interface DocumentIndexResult extends CollectionDocument {
  job_id: string;
}

export type JobKind =
  | "index_upload"
  | "index_s3"
  | "index_gcs"
  | "index_azure"
  | "reembed_space"
  | "promote";

export type JobItemStatus = "pending" | "running" | "done" | "failed";

export interface JobItem {
  id: string;
  document_id: string | null;
  source_ref: string;
  status: JobItemStatus;
  error_reason: string | null;
  attempts: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface Job {
  id: string;
  collection_id: string | null;
  kind: JobKind;
  status: JobStatus;
  processing_type: ProcessingType | null;
  progress_message: string | null;
  files_total: number;
  files_indexed: number;
  files_partial: number;
  files_failed: number;
  error_reason: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobDetail extends Job {
  items: JobItem[];
}

export interface JobPage {
  jobs: Job[];
  next_cursor: string | null;
}

export interface WorkerStatus {
  alive: boolean;
  reachable: boolean;
  queue_depth: number | null;
  detail: string | null;
}

export interface ActiveDocument {
  id: string;
  collection_name: string;
  filename: string;
  status: DocumentStatus;
  processing_type: ProcessingType;
  created_at: string;
}

export interface IngestActivity {
  documents: ActiveDocument[];
  worker: WorkerStatus;
}

export interface QueryInput {
  question: string;
  top_k?: number;
  generate?: boolean;
  document_id?: string;
  dense_weight?: number;
  lexical_weight?: number;
  use_cache?: boolean;
  strict?: boolean;
}

export interface QueryCitation {
  position: number;
  chunk_id: string;
  document_id: string;
  filename: string;
  page_number: number | null;
}

export interface QuerySource extends QueryCitation {
  chunk_index: number;
  text: string;
  score: number;
  dense_rank: number | null;
  lexical_rank: number | null;
  cited: boolean;
  chunk_type: ChunkType;
  mime_type: string;
  image_url: string | null;
}

export type ChunkType = "text" | "table" | "image_caption" | "visual";

export interface QueryResult {
  question: string;
  answer: string | null;
  refused: boolean;
  citations: QueryCitation[];
  sources: QuerySource[];
  model: string | null;
  latency_ms: number;
  cached: boolean;
  grounding?: number | null;
}

export type QueryStreamEvent =
  | { event: "ready"; data: { collection: string; question: string } }
  | {
      event: "sources";
      data: { sources: QuerySource[] };
    }
  | { event: "delta"; data: { text: string } }
  | {
      event: "done";
      data: QueryResult;
    }
  | { event: "error"; data: { code: string; message: string } };

export type SearchMode = "lexical" | "semantic" | "hybrid";

export interface SearchRequest {
  query: string;
  mode?: SearchMode;
  top_k?: number;
  document_id?: string | null;
  chunk_type?: "text" | "table" | "image_caption" | null;
  mime_type?: string | null;
}

export interface DocumentResult {
  document_id: string;
  filename: string;
  mime_type: string;
  download_url: string;
  matched_chunks: number;
  pages: number[];
  score: number;
  snippets: string[];
}

export interface SearchResult {
  query: string;
  mode: string;
  total_hits: number;
  total_documents: number;
  latency_ms: number;
  results: DocumentResult[];
  facets: Record<string, Record<string, number>> | null;
}

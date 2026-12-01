import { getRuntimeEnv } from "./runtime-env";
import { accessToken, clearSession, readSession, writeSession } from "./session";
import type {
  ApiKey,
  Chat,
  ChatDetail,
  ChatMessageRecord,
  ChatRole,
  Collection,
  CollectionDocument,
  DocumentDownload,
  DocumentIndexResult,
  DocumentPage,
  Environment,
  EnvironmentKind,
  IngestActivity,
  Job,
  JobDetail,
  JobPage,
  JobStatus,
  KeyScope,
  Me,
  Member,
  MembershipRole,
  MintedKey,
  ProcessingType,
  ProvisionedUser,
  QueryInput,
  QueryResult,
  QuerySource,
  QueryStreamEvent,
  RotatedKey,
  SearchRequest,
  SearchResult,
  SignupResult,
  TokenPair,
} from "./types";

export const API_BASE_URL = getRuntimeEnv().apiUrl;

const V1 = "/v1";

const DATA_V1 = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code: string,
    readonly detail?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function authHeaders(): Record<string, string> {
  const token = accessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function toError(response: Response): Promise<ApiError> {
  let detail: unknown;
  let message = `${response.status} ${response.statusText}`;
  let code = "http_error";

  try {
    detail = await response.json();
    if (detail && typeof detail === "object") {
      const body = detail as Record<string, unknown>;
      const err = body.error;
      if (err && typeof err === "object") {
        const shaped = err as Record<string, unknown>;
        if (typeof shaped.message === "string") message = shaped.message;
        if (typeof shaped.code === "string") code = shaped.code;
      } else if (typeof body.detail === "string") {
        message = body.detail;
        code = "validation_error";
      } else if (Array.isArray(body.detail)) {
        const first = body.detail[0] as { msg?: string; loc?: unknown[] } | undefined;
        if (first?.msg) {
          const field = Array.isArray(first.loc) ? first.loc.at(-1) : undefined;
          message = field ? `${String(field)}: ${first.msg}` : first.msg;
        }
        code = "validation_error";
      }
    }
  } catch {
  }

  return new ApiError(response.status, message, code, detail);
}

let refreshing: Promise<TokenPair | null> | null = null;

function refreshOnce(): Promise<TokenPair | null> {
  if (refreshing) return refreshing;

  refreshing = (async () => {
    const stored = readSession();
    if (!stored) return null;
    try {
      const pair = await rawRequest<TokenPair>(`${V1}/auth/refresh`, {
        method: "POST",
        body: JSON.stringify({ refresh_token: stored.refresh_token }),
      });
      writeSession(pair);
      return pair;
    } catch {
      clearSession();
      return null;
    } finally {
      refreshing = null;
    }
  })();

  return refreshing;
}

async function rawSend(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...authHeaders(),
      ...(init.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init.headers,
    },
  });

  if (!response.ok) throw await toError(response);
  return response;
}

function parseBody<T>(response: Response): Promise<T> {
  if (response.status === 204) return Promise.resolve(undefined as T);
  return response.json() as Promise<T>;
}

async function rawRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  return parseBody<T>(await rawSend(path, init));
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  try {
    return await rawSend(path, init);
  } catch (error) {
    const expired =
      error instanceof ApiError &&
      error.status === 401 &&
      readSession() !== null &&
      !path.startsWith(`${V1}/auth/refresh`);

    if (!expired) throw error;

    const pair = await refreshOnce();
    if (!pair) throw error;
    return rawSend(path, init);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  return parseBody<T>(await send(path, init));
}

export const auth = {
  signup: async (input: {
    email: string;
    password: string;
    name?: string;
  }): Promise<SignupResult> => {
    const result = await rawRequest<SignupResult>(`${V1}/auth/signup`, {
      method: "POST",
      body: JSON.stringify(input),
    });
    writeSession(result.tokens);
    return result;
  },

  login: async (input: {
    email: string;
    password: string;
    org_id?: string;
  }): Promise<TokenPair> => {
    const pair = await rawRequest<TokenPair>(`${V1}/auth/login`, {
      method: "POST",
      body: JSON.stringify(input),
    });
    writeSession(pair);
    return pair;
  },

  logout: async (allSessions = false): Promise<void> => {
    const stored = readSession();
    if (stored) {
      try {
        await rawRequest<void>(`${V1}/auth/logout`, {
          method: "POST",
          body: JSON.stringify({
            refresh_token: stored.refresh_token,
            all_sessions: allSessions,
          }),
        });
      } catch {
      }
    }
    clearSession();
  },

  changePassword: async (input: {
    current_password: string;
    new_password: string;
  }): Promise<TokenPair> => {
    const pair = await request<TokenPair>(`${V1}/auth/change-password`, {
      method: "POST",
      body: JSON.stringify(input),
    });
    writeSession(pair);
    return pair;
  },

  switchOrg: async (orgId: string): Promise<TokenPair> => {
    const pair = await request<TokenPair>(`${V1}/auth/switch-org`, {
      method: "POST",
      body: JSON.stringify({ org_id: orgId }),
    });
    writeSession(pair);
    return pair;
  },

  me: () => request<Me>(`${V1}/auth/me`),
};

export const members = {
  list: () =>
    request<{ members: Member[] }>(`${V1}/members`).then((r) => r.members),

  invite: (input: { email: string; role: MembershipRole; name?: string }) =>
    request<ProvisionedUser>(`${V1}/members`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  updateRole: (userId: string, role: MembershipRole) =>
    request<Member>(`${V1}/members/${userId}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),

  remove: (userId: string) =>
    request<void>(`${V1}/members/${userId}`, { method: "DELETE" }),
};

export const environments = {
  list: () =>
    request<{ environments: Environment[] }>(`${V1}/environments`).then(
      (r) => r.environments,
    ),
};

export const chats = {
  list: (env: EnvironmentKind, collection?: string) =>
    request<{ chats: Chat[] }>(
      `${V1}/chats?env=${env}${collection ? `&collection=${encodeURIComponent(collection)}` : ""}`,
    ).then((r) => r.chats),

  create: (env: EnvironmentKind, input: { collection: string; title?: string }) =>
    request<Chat>(`${V1}/chats?env=${env}`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  get: (env: EnvironmentKind, chatId: string) =>
    request<ChatDetail>(`${V1}/chats/${chatId}?env=${env}`),

  append: (
    env: EnvironmentKind,
    chatId: string,
    input: {
      role: ChatRole;
      content: string;
      refused?: boolean;
      payload?: Record<string, unknown>;
    },
  ) =>
    request<ChatMessageRecord>(`${V1}/chats/${chatId}/messages?env=${env}`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  remove: async (env: EnvironmentKind, chatId: string): Promise<void> => {
    await send(`${V1}/chats/${chatId}?env=${env}`, { method: "DELETE" });
  },
};

export const chunks = {
  imageUrl: (env: EnvironmentKind, chunkId: string) =>
    request<{ chunk_id: string; image_url: string | null }>(
      `${V1}/chunks/${chunkId}/image?env=${env}`,
    ).then((r) => r.image_url),
};

export const collections = {
  list: (env: EnvironmentKind) =>
    request<{ collections: Collection[] }>(
      `${V1}/collections?env=${env}`,
    ).then((r) => r.collections),

  create: (
    env: EnvironmentKind,
    input: { name: string; title?: string; description?: string },
  ) =>
    request<Collection>(`${V1}/collections?env=${env}`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  get: (env: EnvironmentKind, name: string) =>
    request<Collection>(`${V1}/collections/${name}?env=${env}`),

  update: (
    env: EnvironmentKind,
    name: string,
    patch: { title?: string | null; description?: string | null },
  ) =>
    request<Collection>(`${V1}/collections/${name}?env=${env}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  remove: (env: EnvironmentKind, name: string) =>
    request<void>(`${V1}/collections/${name}?env=${env}`, { method: "DELETE" }),

  promote: (env: EnvironmentKind, name: string, target: EnvironmentKind) =>
    request<Collection>(`${V1}/collections/${name}/promote?env=${env}`, {
      method: "POST",
      body: JSON.stringify({ target }),
    }),
};

export const documents = {
  list: (
    env: EnvironmentKind,
    collectionName: string,
    params?: { limit?: number; cursor?: string | null },
  ) => {
    const query = new URLSearchParams({ env });
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.cursor) query.set("cursor", params.cursor);
    return request<DocumentPage>(
      `${V1}/collections/${collectionName}/documents?${query}`,
    );
  },

  get: (env: EnvironmentKind, collectionName: string, documentId: string) =>
    request<CollectionDocument>(
      `${V1}/collections/${collectionName}/documents/${documentId}?env=${env}`,
    ),

  upload: async (
    env: EnvironmentKind,
    collectionName: string,
    input: {
      file: File;
      processingType: ProcessingType;
      metadata?: Record<string, unknown>;
    },
  ): Promise<{ document: CollectionDocument; created: boolean }> => {
    const body = new FormData();
    body.append("file", input.file);
    body.append("processing_type", input.processingType);
    if (input.metadata !== undefined) {
      body.append("metadata", JSON.stringify(input.metadata));
    }

    const response = await send(
      `${V1}/collections/${collectionName}/documents?env=${env}`,
      { method: "POST", body },
    );
    return {
      document: await parseBody<CollectionDocument>(response),
      created: response.status === 201,
    };
  },

  index: (
    env: EnvironmentKind,
    collectionName: string,
    documentId: string,
    force = false,
  ) =>
    request<DocumentIndexResult>(
      `${V1}/collections/${collectionName}/documents/${documentId}/index?env=${env}${
        force ? "&force=true" : ""
      }`,
      { method: "POST" },
    ),

  downloadUrl: (env: EnvironmentKind, collectionName: string, documentId: string) =>
    request<DocumentDownload>(
      `${V1}/collections/${collectionName}/documents/${documentId}/download?env=${env}`,
    ),

  remove: (env: EnvironmentKind, collectionName: string, documentId: string) =>
    request<void>(
      `${V1}/collections/${collectionName}/documents/${documentId}?env=${env}`,
      { method: "DELETE" },
    ),
};

function normalizeNewlines(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
}

function parseSseFrame(frame: string): { name: string; raw: string } | null {
  let name = "message";
  const dataLines: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith(":")) continue;
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  return dataLines.length === 0 ? null : { name, raw: dataLines.join("\n") };
}

export const ingest = {
  activity: (env: EnvironmentKind) =>
    request<IngestActivity>(`${V1}/ingest/activity?env=${env}`),

  events: async (
    env: EnvironmentKind,
    onEvent: (event: string, data: unknown) => void,
    signal: AbortSignal,
  ): Promise<void> => {
    const response = await fetch(
      `${API_BASE_URL}${V1}/ingest/events?env=${env}`,
      {
        method: "GET",
        headers: { ...authHeaders(), Accept: "text/event-stream" },
        signal,
      },
    );

    if (!response.ok) throw await toError(response);
    if (!response.body) {
      throw new ApiError(0, "This browser cannot read the event stream.", "stream_unsupported");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    function dispatch(parsed: { name: string; raw: string } | null) {
      if (!parsed) return;
      try {
        onEvent(parsed.name, JSON.parse(parsed.raw));
      } catch {
        onEvent(parsed.name, parsed.raw);
      }
    }

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer = normalizeNewlines(buffer + decoder.decode(value, { stream: true }));

        let split = buffer.indexOf("\n\n");
        while (split !== -1) {
          dispatch(parseSseFrame(buffer.slice(0, split)));
          buffer = buffer.slice(split + 2);
          split = buffer.indexOf("\n\n");
        }
      }
      dispatch(parseSseFrame(buffer));
    } finally {
      reader.releaseLock();
    }
  },
};

export const query = {
  run: (env: EnvironmentKind, collectionName: string, input: QueryInput) =>
    request<QueryResult>(`${V1}/collections/${collectionName}/query?env=${env}`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  stream: async (
    env: EnvironmentKind,
    collectionName: string,
    input: QueryInput,
    handlers: {
      onSources?: (sources: QuerySource[]) => void;
      onDelta?: (text: string) => void;
    } = {},
  ): Promise<QueryResult> => {
    const response = await send(
      `${V1}/collections/${collectionName}/query/stream?env=${env}`,
      {
        method: "POST",
        body: JSON.stringify(input),
        headers: { Accept: "text/event-stream" },
      },
    );
    if (!response.body) {
      throw new ApiError(0, "This browser cannot read the event stream.", "stream_unsupported");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    function handle(parsed: { name: string; raw: string } | null): QueryResult | undefined {
      if (!parsed) return undefined;

      let data: QueryStreamEvent["data"];
      try {
        data = JSON.parse(parsed.raw);
      } catch {
        return undefined;
      }

      switch (parsed.name) {
        case "ready":
          return undefined;
        case "sources":
          handlers.onSources?.((data as { sources: QuerySource[] }).sources);
          return undefined;
        case "delta":
          handlers.onDelta?.((data as { text: string }).text);
          return undefined;
        case "done":
          return data as QueryResult;
        case "error": {
          const shaped = data as { code?: string; message?: string };
          throw new ApiError(
            0,
            shaped.message ?? "The query failed mid-stream.",
            shaped.code ?? "stream_error",
          );
        }
        default:
          return undefined;
      }
    }

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer = normalizeNewlines(buffer + decoder.decode(value, { stream: true }));

        let split = buffer.indexOf("\n\n");
        while (split !== -1) {
          const result = handle(parseSseFrame(buffer.slice(0, split)));
          buffer = buffer.slice(split + 2);
          split = buffer.indexOf("\n\n");
          if (result) return result;
        }
      }
      const result = handle(parseSseFrame(buffer));
      if (result) return result;
    } finally {
      reader.releaseLock();
    }

    throw new ApiError(
      0,
      "The answer stream ended before the result arrived.",
      "stream_truncated",
    );
  },

  clearCache: (env: EnvironmentKind, collectionName: string) =>
    request<void>(`${V1}/collections/${collectionName}/query/cache?env=${env}`, {
      method: "DELETE",
    }),
};

export const search = {
  run: (env: EnvironmentKind, collectionName: string, input: SearchRequest) =>
    request<SearchResult>(`${V1}/collections/${collectionName}/search?env=${env}`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
};

export const jobs = {
  list: (
    env: EnvironmentKind,
    params?: { status?: JobStatus; collectionId?: string; limit?: number; cursor?: string },
  ) => {
    const search = new URLSearchParams({ env });
    if (params?.status) search.set("status", params.status);
    if (params?.collectionId) search.set("collection_id", params.collectionId);
    if (params?.limit) search.set("limit", String(params.limit));
    if (params?.cursor) search.set("cursor", params.cursor);
    return request<JobPage>(`${V1}/jobs?${search}`);
  },

  get: (env: EnvironmentKind, jobId: string) =>
    request<JobDetail>(`${V1}/jobs/${jobId}?env=${env}`),

  cancel: (env: EnvironmentKind, jobId: string) =>
    request<Job>(`${V1}/jobs/${jobId}/cancel?env=${env}`, { method: "POST" }),
};

export const dataPlane = {
  query: (
    apiKey: string,
    collectionName: string,
    input: QueryInput,
    idempotencyKey?: string,
  ) =>
    rawKeyedRequest<QueryResult>(
      apiKey,
      `${DATA_V1}/collections/${collectionName}/query`,
      {
        method: "POST",
        body: JSON.stringify(input),
        headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      },
    ),

  collections: (apiKey: string) =>
    rawKeyedRequest<{ collections: Collection[] }>(apiKey, `${DATA_V1}/collections`),

  job: (apiKey: string, jobId: string) =>
    rawKeyedRequest<JobDetail>(apiKey, `${DATA_V1}/jobs/${jobId}`),

  downloadUrl: (apiKey: string, collectionName: string, documentId: string) =>
    rawKeyedRequest<DocumentDownload>(
      apiKey,
      `${DATA_V1}/collections/${collectionName}/documents/${documentId}/download`,
    ),
};

async function rawKeyedRequest<T>(
  apiKey: string,
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers as Record<string, string> | undefined),
      Authorization: `Bearer ${apiKey}`,
    },
  });
  if (!response.ok) throw await toError(response);
  return parseBody<T>(response);
}

export const apiKeys = {
  list: (params?: { env?: EnvironmentKind; includeRevoked?: boolean }) => {
    const query = new URLSearchParams();
    if (params?.env) query.set("env", params.env);
    if (params?.includeRevoked) query.set("include_revoked", "true");
    const suffix = query.size ? `?${query}` : "";
    return request<{ keys: ApiKey[] }>(`${V1}/keys${suffix}`).then((r) => r.keys);
  },

  create: (input: { env: EnvironmentKind; name?: string; scopes?: KeyScope[] }) =>
    request<MintedKey>(`${V1}/keys`, {
      method: "POST",
      body: JSON.stringify(input),
    }),

  rename: (keyId: string, name: string) =>
    request<ApiKey>(`${V1}/keys/${keyId}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),

  rotate: (keyId: string) =>
    request<RotatedKey>(`${V1}/keys/${keyId}/rotate`, { method: "POST" }),

  revoke: (keyId: string) =>
    request<void>(`${V1}/keys/${keyId}`, { method: "DELETE" }),
};

export const health = () => request<{ status: string }>("/health");

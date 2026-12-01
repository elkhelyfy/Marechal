<p align="center">
  <img src=".github/assets/logo.avif" alt="Marechal logo" width="160">
</p>

<h1 align="center">Marechal</h1>

<p align="center"><strong>File search and RAG (retrieval-augmented generation) API.</strong></p>

Marechal connects to your storage buckets and drives, such as **S3, R2, GCS, Supabase** and business systems, and turns the documents inside them into a searchable, question-answerable knowledge base with cited answers.

It handles the full pipeline: **parsing** (PDF, DOCX, scanned documents, images), **VLM**, **OCR**, **embedding**, **indexing** and **evaluation**.

---

## Features

### Ingestion
- **Many formats**: PDF, DOCX, PPTX, XLSX, HTML, CSV, TXT, Markdown, TIFF and images (PNG, JPG, WEBP, GIF).
- **Layout-aware parsing** with [Docling]: reading order, headings, tables and figures, with page headers and footers removed.
- **Per-page OCR escalation**: each page is checked for missing or garbled text. Pages that fail are sent to a vision-language model for OCR, and pages with nothing to read are dropped.
- **VLM figure descriptions**: charts, diagrams and photos get text descriptions, so the content inside them is searchable.
- **Contextual chunking**: token-aware chunks, each enriched with a short LLM-written summary of where it sits in the document.
- **Quality gate**: every document gets an `ok`, `partial` or `failed` verdict, with page-level provenance (parsed, OCR'd, dropped).
- **Two processing tiers**: `basic` for speed and `advanced` for difficult documents.
- **Storage sources**: direct upload, plus S3-compatible storage (AWS S3, Cloudflare R2, MinIO, Supabase Storage) and GCS.
- **Background jobs**: batch indexing, live progress over Server-Sent Events, and partial-failure reporting.

### Retrieval and answers
- **Hybrid search**: dense vectors (Qdrant), keyword search (Meilisearch) and optional image search, merged with weighted Reciprocal Rank Fusion.
- **Reranking** with a cross-encoder reranker.
- **Grounded answers with citations**: every claim links back to its source chunk, page and document.
- **Refusal when unsure**: when retrieval confidence is below a threshold, the API refuses instead of hallucinating (`strict` mode, on by default).
- **Streaming answers** over SSE: sources first, then answer tokens, then the final cited response.
- **Answer and embedding caching** in Redis.
- **Multi-turn chats**, stored per user.

### Platform
- **Multi-tenant by design**: organizations, members with roles (owner, admin, member) and PostgreSQL row-level security.
- **Environments**: development, staging and production, with promotion between them.
- **API keys** scoped to `query`, `index` and `manage`, each tied to one environment.
- **Idempotent writes** via the `Idempotency-Key` header.
- **Pluggable model providers**: SiliconFlow, OpenRouter and Cohere, chosen per model with `model@provider`.
- **Observability**: structured JSON logs and Prometheus metrics for the API and the worker.
- **Evaluation harness**: a question set with expected answers and expected refusals, plus regression checks against a baseline.

### Web app
A Next.js dashboard with chat over your collections, collection and document management, live indexing progress, API key management, an interactive API playground, built-in API docs, a sync manager for buckets, and usage and evaluation pages.

---

## Architecture

```
            ┌──────────────┐        ┌───────────────────────────────┐
 Browser ──►│  Frontend    │──────► │  API (FastAPI)                │
            │  Next.js     │  HTTP  │  /v1      management plane    │
            └──────────────┘  SSE   │  /api/v1  data plane (API key)│
                                    └──────┬───────────┬────────────┘
                                           │ jobs      │ query
                                           ▼           ▼
                                    ┌────────────┐  ┌──────────────────────────┐
                                    │  Worker    │  │ Retrieval                │
                                    │  (arq)     │  │ dense + lexical + image  │
                                    │ parse→OCR→ │  │ → RRF → rerank → LLM     │
                                    │ VLM→chunk→ │  └──────────────────────────┘
                                    │ embed→index│
                                    └─────┬──────┘
        ┌──────────────┬──────────────┬───┴──────────┬──────────────┐
        ▼              ▼              ▼              ▼              ▼
   PostgreSQL       Redis          MinIO/S3       Qdrant       Meilisearch
   (metadata,      (queue,        (files,        (vectors)    (keyword
    RLS tenancy)    cache, SSE)    figures)                     index)
```

## Tech stack

| Layer | Technology |
|---|---|
| API | Python 3.14, FastAPI, SQLAlchemy (async), Alembic, Pydantic |
| Worker | arq (Redis queue) |
| Parsing | Docling, ONNX Runtime, VLM-based OCR |
| Storage | PostgreSQL 17, MinIO / S3, Qdrant, Meilisearch, Redis |
| Models | SiliconFlow, OpenRouter, Cohere (embeddings, reranking, generation, vision) |
| Frontend | Next.js 16, React 19, Tailwind CSS 4, TypeScript |
| Ops | Docker Compose, Caddy (optional TLS proxy), Prometheus metrics |

---

## Quick start (Docker)

Requirements: Docker with Compose v2.24+, and an API key for at least one model provider.

```bash
git clone <your-repo-url> marechal
cd marechal
cp env.example .env
```

Edit `.env` and set at least:

```env
SILICONFLOW_API_KEY=...
OPENROUTER_API_KEY=...
JWT_SECRET=<a long random string>
AUTH_STATIC_TOKEN=<a long random string>
```

Then start everything:

```bash
docker compose up -d --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| API | http://localhost:8000 |
| API reference (OpenAPI) | http://localhost:8000/docs |
| MinIO console | http://localhost:9001 |

Database migrations run automatically in the one-shot `migrate` service before the API and the worker start.

To add HTTPS with Caddy, set `DOMAIN` in `.env` and run:

```bash
docker compose --profile proxy up -d
```

Common commands:

```bash
docker compose logs -f api worker
docker compose up -d frontend
docker compose down
docker compose down -v
```

`docker compose up -d frontend` applies a changed `PUBLIC_API_URL` without a rebuild. `docker compose down -v` deletes all data volumes.

---

## Configuration

All settings live in `.env`, which is created from `env.example`. The most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `AI_PROVIDER` | `siliconflow` | Default model provider |
| `SILICONFLOW_API_KEY` / `OPENROUTER_API_KEY` / `COHERE_API_KEY` | – | Provider credentials |
| `MODEL_EMBED` | `Qwen/Qwen3-Embedding-8B` | Embedding model |
| `MODEL_GENERATE` | `google/gemini-3.7-flash@openrouter` | Answer model (`model@provider`) |
| `MODEL_RERANK` | `Qwen/Qwen3-Reranker-8B` | Reranker |
| `MODEL_VISION` / `MODEL_OCR` | Qwen3-VL | Figure descriptions and OCR |
| `IMAGE_SEARCH_ENABLED` | `false` | Image vectors for visual retrieval (Cohere) |
| `REFUSAL_SCORE_THRESHOLD` | `0.35` | Minimum retrieval score before answering |
| `TOP_K_RETRIEVE` / `TOP_K_RERANK` | `30` / `5` | Candidates retrieved and passages kept |
| `CHUNK_TOKENS` / `CHUNK_OVERLAP_TOKENS` | `450` / `60` | Chunking |
| `MAX_UPLOAD_MB` | `100` | Upload size limit |
| `PUBLIC_API_URL` | `http://localhost:8000` | API URL as the browser sees it |
| `S3_PUBLIC_ENDPOINT_URL` | `http://localhost:9000` | Storage URL used in signed download links |
| `API_WORKERS` / `WORKER_MEMORY` | `2` / `4g` | Container sizing |

---

## Using the API

Create an API key in the web app (**API keys** page). Then:

```bash
export API=http://localhost:8000/api/v1
export AUTH="Authorization: Bearer $MARECHAL_API_KEY"

curl -X PUT "$API/collections/handbook" -H "$AUTH" \
  -H 'Content-Type: application/json' -d '{"title": "Employee handbook"}'

DOC=$(curl -s -X POST "$API/collections/handbook/documents" -H "$AUTH" \
  -F 'file=@handbook.pdf' -F 'processing_type=basic' | jq -r .id)

curl -X POST "$API/collections/handbook/documents/$DOC/index" -H "$AUTH"

curl -s "$API/collections/handbook/documents/$DOC" -H "$AUTH" | jq .status

curl -X POST "$API/collections/handbook/query" -H "$AUTH" \
  -H 'Content-Type: application/json' \
  -d '{"question": "How much parental leave do I get?"}'
```

These calls create the collection, upload a file, queue it for indexing, check its status until it is `done`, and then ask a question.

### Data-plane endpoints (`/api/v1`)

| Method | Path | Description |
|---|---|---|
| `PUT` | `/collections/{name}` | Create or update a collection (idempotent) |
| `GET` | `/collections` · `/collections/{name}` | List collections or get one |
| `PATCH` / `DELETE` | `/collections/{name}` | Update or delete a collection |
| `POST` | `/collections/{name}/documents` | Upload a document |
| `POST` | `/collections/{name}/documents/batch` | Upload several documents |
| `POST` | `/collections/{name}/documents/{id}/index` | Queue indexing |
| `POST` | `/collections/{name}/documents/index-batch` | Queue indexing for many documents |
| `GET` | `/collections/{name}/documents/{id}` | Document status and quality verdict |
| `GET` | `/collections/{name}/documents/{id}/download` | Signed download URL |
| `DELETE` | `/collections/{name}/documents/{id}` | Delete a document |
| `GET` | `/jobs/{id}` | Job progress |
| `POST` | `/collections/{name}/search` | Hybrid search, without generation |
| `POST` | `/collections/{name}/query` | Cited answer |
| `POST` | `/collections/{name}/query/stream` | Streaming cited answer (SSE) |

The management plane (`/v1`) covers auth, members, environments, API keys, chats and jobs for the web app. Full interactive docs are at `/docs` on the API, and in the web app under **Docs**.

---

## Project structure

```
.
├── docker-compose.yml        Full stack: infrastructure, migrate, api, worker, frontend, caddy
├── env.example               Configuration template (copy to .env)
├── Caddyfile                 Optional HTTPS reverse proxy
├── backend/
│   ├── app/
│   │   ├── api/              HTTP routes (v1 data plane, mgmt management plane)
│   │   ├── pipeline/         parse → OCR routing → figures → chunk → context → index
│   │   ├── retrieval/        Hybrid search, RRF fusion, reranking
│   │   ├── ai/               Provider clients: embed, generate, vision, OCR, image embed
│   │   ├── services/         Business logic (ingestion, query, jobs, keys, ...)
│   │   ├── db/               SQLAlchemy models and enums
│   │   ├── clients/          Postgres, Redis, S3, Qdrant, Meilisearch
│   │   ├── core/             Config, security, permissions, tenancy, logging, metrics
│   │   ├── main.py           FastAPI app
│   │   └── worker.py         arq worker
│   ├── migrations/           Alembic migrations (schema, RLS policies, roles)
│   ├── eval/                 RAG evaluation harness
│   ├── scripts/              Maintenance scripts
│   ├── tests/                Pytest suite
│   └── Dockerfile
└── frontend/
    ├── app/                  Next.js App Router pages
    ├── components/           UI components
    ├── lib/                  API client, types, runtime config
    └── Dockerfile
```

---

## Development

Run the infrastructure in Docker and the apps on your machine:

```bash
docker compose up -d postgres redis minio meilisearch qdrant
```

Because these services don't publish ports by default, expose the ones you need (for example `5432`, `6379`, `7700`, `6333`) in a `docker-compose.override.yml`.

Backend (requires [uv]):

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run arq app.worker.WorkerSettings
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

### Tests, lint and evaluation

```bash
cd backend
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run python -m eval.run
```

```bash
cd frontend
npm run lint
npx tsc --noEmit
```

The evaluation harness reads `backend/eval/questions.yaml`: questions with expected facts and expected sources, plus unanswerable questions the system must refuse. It reports answer accuracy, refusal accuracy and regressions against a stored baseline.

---

## License

Released under the [MIT License](LICENSE).

[Docling]: https://github.com/docling-project/docling
[uv]: https://docs.astral.sh/uv/

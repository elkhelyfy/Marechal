from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.ai import provider
from app.api.errors import register_error_handlers
from app.api.mgmt.router import mgmt_router
from app.api.v1.router import data_router
from app.clients import meili, pg, qdrant, s3
from app.clients import redis as redis_client
from app.core.config import settings
from app.core.logging import configure as configure_logging
from app.core.observability import instrument

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await pg.ping()
    await s3.ensure_bucket()
    yield
    await pg.dispose()
    await redis_client.close()
    await qdrant.close()
    await meili.close()
    await provider.close_all()


app = FastAPI(
    title="Marechal API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

instrument(app)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(response: Response) -> dict[str, str]:
    body = {"status": "ready"}
    probes = [
        ("postgres", pg.ping),
        ("storage", s3.ping),
        ("redis", redis_client.ping),
        ("qdrant", qdrant.ping),
    ]
    if settings.meili_enabled:
        probes.append(("meilisearch", meili.ping))
    else:
        body["meilisearch"] = "disabled"

    for name, probe in probes:
        try:
            await probe()
        except Exception as exc:
            body["status"] = "unavailable"
            body[name] = type(exc).__name__
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        else:
            body[name] = "ok"
    return body


app.include_router(mgmt_router)
app.include_router(data_router)

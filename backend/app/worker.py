import logging
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

from app.ai import embed, image_embed, provider, vision
from app.clients import meili, pg, qdrant, s3
from app.clients import redis as redis_client
from app.core.config import settings
from app.core.logging import configure as configure_logging
from app.core.observability import serve_worker_metrics
from app.db.session import management_session
from app.pipeline import parse
from app.pipeline.index import index_document
from app.services import idempotency as idempotency_service
from app.services import jobs as jobs_service
from app.services.reclaim import reclaim_collection

configure_logging()

logger = logging.getLogger(__name__)


async def startup(ctx: dict) -> None:
    serve_worker_metrics()

    await pg.ping()
    await s3.ping()
    await redis_client.ping()
    await qdrant.ping()
    if settings.meili_enabled:
        await meili.ping()

    await embed.verify_model()

    await vision.verify_model()

    await image_embed.verify_model()

    parse.warm()
    logger.info("worker_ready", extra={"embed_model": settings.model_embed})


async def shutdown(ctx: dict) -> None:
    await pg.dispose()
    await redis_client.close()
    await qdrant.close()
    await meili.close()
    await provider.close_all()


async def index_document_task(
    ctx: dict, document_id: str, env_id: str, job_item_id: str | None = None
) -> dict[str, int | str | None]:
    item_id = UUID(job_item_id) if job_item_id else None
    env = UUID(env_id)

    if item_id is not None:
        claimed = await jobs_service.claim_item(env, item_id)
        if claimed is None:
            logger.info("index_task_not_claimed", extra={"job_item_id": job_item_id})
            return {"document_id": document_id, "status": "skipped", "job_item_id": job_item_id}

    try:
        result = await index_document(UUID(document_id), env)
    except LookupError as exc:
        logger.info("index_task_skipped", extra={"document_id": document_id, "reason": str(exc)})
        if item_id is not None:
            await jobs_service.item_failed(env, item_id, reason=str(exc))
        return {"document_id": document_id, "status": "skipped", "job_item_id": job_item_id}
    except Exception as exc:
        if item_id is not None and _is_final_try(ctx):
            await jobs_service.item_failed(env, item_id, reason=f"{type(exc).__name__}: {exc}")
        raise

    if item_id is not None:
        await jobs_service.item_succeeded(
            env,
            item_id,
            reason=None if result.verdict == "ok" else result.verdict_reason,
        )

    return {
        "document_id": str(result.document_id),
        "status": "done",
        "chunks": result.chunks,
        "pages": result.pages,
        "verdict": result.verdict,
        "lost_pages": len(result.lost_pages),
        "model_read_pages": len(result.model_read_pages),
        "job_item_id": job_item_id,
    }


def _is_final_try(ctx: dict) -> bool:
    try_number = ctx.get("job_try")
    max_tries = ctx.get("max_tries")
    if try_number is None or max_tries is None:
        return True
    return try_number >= max_tries


async def reclaim_collection_task(
    ctx: dict, collection_id: str, env_id: str
) -> dict[str, int | str]:
    return await reclaim_collection(UUID(collection_id), UUID(env_id))


async def sweep_idempotency_keys_task(ctx: dict) -> dict[str, int]:
    async with management_session() as session:
        deleted = await idempotency_service.sweep_expired(session)
    if deleted:
        logger.info("idempotency_swept", extra={"deleted": deleted})
    return {"deleted": deleted}


async def ping(ctx: dict) -> str:
    return "pong"


class WorkerSettings:
    functions: list = [
        index_document_task,
        reclaim_collection_task,
        sweep_idempotency_keys_task,
        ping,
    ]

    cron_jobs = [cron(sweep_idempotency_keys_task, minute=17, run_at_startup=False)]

    on_startup = startup
    on_shutdown = shutdown

    redis_settings = RedisSettings.from_dsn(settings.redis_url)

    max_jobs = settings.worker_max_jobs

    job_timeout = 1800

    health_check_interval = 5

    max_tries = 2

import logging
from uuid import UUID

from app.clients import redis

logger = logging.getLogger(__name__)

_CHANNEL_PREFIX = "ingest:"


def channel_for(env_id: UUID) -> str:
    return f"{_CHANNEL_PREFIX}{env_id.hex}"


async def document_changed(
    env_id: UUID,
    document_id: UUID,
    status: str,
    *,
    filename: str | None = None,
) -> None:
    await redis.publish(
        channel_for(env_id),
        {
            "type": "document.status",
            "document_id": str(document_id),
            "status": status,
            "filename": filename,
        },
    )


async def job_changed(env_id: UUID, job_id: UUID, status: str) -> None:
    await redis.publish(
        channel_for(env_id),
        {"type": "job.status", "job_id": str(job_id), "status": status},
    )

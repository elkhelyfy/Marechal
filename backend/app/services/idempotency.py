import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, ValidationFailed
from app.db.model.idempotency_key import IdempotencyKey

logger = logging.getLogger(__name__)

MAX_KEY_LENGTH = 255


@dataclass(frozen=True, slots=True)
class IdempotencyContext:
    key: str | None
    request_hash: str


def fingerprint(method: str, path: str, query: str, body: bytes) -> str:
    digest = hashlib.sha256()
    for part in (method.upper().encode(), path.encode(), query.encode()):
        digest.update(part)
        digest.update(b"\0")
    digest.update(body)
    return digest.hexdigest()


def require_api_key(api_key_id: UUID | None, key: str | None) -> UUID | None:
    if key is None:
        return None
    if api_key_id is None:
        raise ValidationFailed(
            "`Idempotency-Key` is only supported on API-key requests",
            code="idempotency_unsupported",
        )
    return api_key_id


async def check(
    session: AsyncSession,
    api_key_id: UUID | None,
    idem: IdempotencyContext,
) -> dict[str, Any] | None:
    owner = require_api_key(api_key_id, idem.key)
    if owner is None:
        return None

    reserved = await session.execute(
        insert(IdempotencyKey)
        .values(api_key_id=owner, idem_key=idem.key, request_hash=idem.request_hash, response=None)
        .on_conflict_do_nothing(index_elements=["api_key_id", "idem_key"])
        .returning(IdempotencyKey.idem_key)
    )
    if reserved.scalar_one_or_none() is not None:
        return None

    existing = await session.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.api_key_id == owner, IdempotencyKey.idem_key == idem.key
        )
    )
    if existing is None:
        return None

    if existing.request_hash != idem.request_hash:
        raise ValidationFailed(
            "this Idempotency-Key was already used for a different request",
            code="idempotency_key_reuse",
        )
    if existing.response is None:
        raise Conflict(
            "a request with this Idempotency-Key is still in progress",
            code="idempotency_in_progress",
        )

    logger.info("idempotency_replay", extra={"api_key_id": str(owner)})
    return existing.response


async def record(
    session: AsyncSession,
    api_key_id: UUID | None,
    idem: IdempotencyContext,
    response: dict[str, Any],
) -> None:
    owner = require_api_key(api_key_id, idem.key)
    if owner is None:
        return

    row = await session.get(IdempotencyKey, (owner, idem.key))
    if row is None:
        logger.warning("idempotency_record_without_reservation", extra={"api_key_id": str(owner)})
        return
    row.response = response


async def sweep_expired(session: AsyncSession) -> int:
    result = await session.execute(
        delete(IdempotencyKey).where(IdempotencyKey.expires_at < datetime.now(UTC))
    )
    return result.rowcount or 0

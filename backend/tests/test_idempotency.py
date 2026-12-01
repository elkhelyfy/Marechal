import io
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.clients import pg, s3
from app.core.config import settings
from app.core.exceptions import ValidationFailed
from app.db.model.idempotency_key import IdempotencyKey
from app.db.model.job import Job
from app.db.session import management_session, tenant_session
from app.services import idempotency as idempotency_service

V1 = "/v1"
API = "/api/v1"

OWNER_PASSWORD = "correct-horse-battery"
TXT = b"the quarterly figures are attached\n"


@pytest.fixture(autouse=True)
async def _storage():
    try:
        await s3.ensure_bucket()
    except Exception as exc:
        pytest.skip(f"object storage unavailable at {settings.s3_endpoint_url}: {exc!r}")


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _keyed(key: str, idem: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "Idempotency-Key": idem}


async def _signup(client: AsyncClient, email: str = "owner@example.com") -> str:
    response = await client.post(
        f"{V1}/auth/signup",
        json={
            "email": email,
            "password": OWNER_PASSWORD,
            "org_name": "Acme Consulting",
            "name": "Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["tokens"]["access_token"]


async def _api_key(client: AsyncClient, token: str, env: str = "development") -> str:
    response = await client.post(
        f"{V1}/keys",
        json={"env": env, "scopes": ["query", "index", "manage"]},
        headers=_auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()["api_key"]


async def _document(client: AsyncClient, key: str, *, filename: str = "report.txt") -> str:
    ensured = await client.put(f"{API}/collections/reports", json={}, headers=_auth(key))
    assert ensured.status_code in (200, 201), ensured.text

    uploaded = await client.post(
        f"{API}/collections/reports/documents",
        files={"file": (filename, io.BytesIO(filename.encode() + TXT), "text/plain")},
        data={"processing_type": "basic"},
        headers=_auth(key),
    )
    assert uploaded.status_code == 201, uploaded.text
    return uploaded.json()["id"]


def _index_path(document_id: str, *, force: bool = False) -> str:
    path = f"{API}/collections/reports/documents/{document_id}/index"
    return f"{path}?force=true" if force else path


async def _env_id(client: AsyncClient, token: str, kind: str = "development") -> UUID:
    envs = (await client.get(f"{V1}/environments", headers=_auth(token))).json()["environments"]
    return UUID(next(e["id"] for e in envs if e["kind"] == kind))


async def _job_count(env: UUID) -> int:
    async with tenant_session(env) as session:
        return await session.scalar(select(func.count(Job.id)))


async def test_a_retry_with_the_same_key_replays_and_does_no_work(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    env = await _env_id(client, token)
    document_id = await _document(client, key)

    first = await client.post(_index_path(document_id), headers=_keyed(key, "retry-1"))
    second = await client.post(_index_path(document_id), headers=_keyed(key, "retry-1"))

    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    assert first.json() == second.json()
    assert await _job_count(env) == 1


async def test_without_the_header_the_retry_is_a_409(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    first = await client.post(_index_path(document_id), headers=_auth(key))
    second = await client.post(_index_path(document_id), headers=_auth(key))

    assert first.status_code == 202, first.text
    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] == "index_in_flight"


async def test_the_replayed_body_carries_the_original_job_id(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    first = await client.post(_index_path(document_id), headers=_keyed(key, "retry-2"))
    job_id = first.json()["job_id"]

    second = await client.post(_index_path(document_id), headers=_keyed(key, "retry-2"))
    assert second.json()["job_id"] == job_id

    job = await client.get(f"{API}/jobs/{job_id}", headers=_auth(key))
    assert job.status_code == 200, job.text


async def test_the_same_key_with_a_different_request_is_rejected(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    first = await client.post(_index_path(document_id), headers=_keyed(key, "reused"))
    assert first.status_code == 202, first.text

    second = await client.post(_index_path(document_id, force=True), headers=_keyed(key, "reused"))
    assert second.status_code == 422, second.text
    assert second.json()["error"]["code"] == "idempotency_key_reuse"


async def test_a_different_key_is_a_different_slot(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    first = await client.post(_index_path(document_id), headers=_keyed(key, "one"))
    second = await client.post(_index_path(document_id), headers=_keyed(key, "two"))

    assert first.status_code == 202, first.text
    assert second.status_code == 409, second.text


async def test_slots_are_scoped_to_the_api_key(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    first_key = await _api_key(client, token)
    second_key = await _api_key(client, token)
    document_id = await _document(client, first_key)

    first = await client.post(_index_path(document_id), headers=_keyed(first_key, "shared"))
    second = await client.post(_index_path(document_id), headers=_keyed(second_key, "shared"))

    assert first.status_code == 202, first.text
    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] == "index_in_flight"


async def test_an_overlong_key_is_rejected(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    response = await client.post(
        _index_path(document_id),
        headers=_keyed(key, "x" * (idempotency_service.MAX_KEY_LENGTH + 1)),
    )
    assert response.status_code == 422, response.text


async def test_a_failed_request_does_not_burn_the_key(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)

    missing = await client.post(_index_path(str(uuid4())), headers=_keyed(key, "recovered"))
    assert missing.status_code == 404, missing.text

    retried = await client.post(_index_path(document_id), headers=_keyed(key, "recovered"))
    assert retried.status_code == 202, retried.text


async def test_nothing_is_stored_for_a_failed_request(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    await _document(client, key)

    await client.post(_index_path(str(uuid4())), headers=_keyed(key, "never-stored"))

    async with management_session() as session:
        rows = await session.scalar(select(func.count()).select_from(IdempotencyKey))
    assert rows == 0


def test_the_fingerprint_covers_method_path_query_and_body() -> None:
    fp = idempotency_service.fingerprint
    base = fp("POST", "/a", "", b'{"q":1}')

    assert fp("POST", "/a", "", b'{"q":1}') == base
    assert fp("PUT", "/a", "", b'{"q":1}') != base
    assert fp("POST", "/b", "", b'{"q":1}') != base
    assert fp("POST", "/a", "force=true", b'{"q":1}') != base
    assert fp("POST", "/a", "", b'{"q":2}') != base


def test_the_method_is_compared_case_insensitively() -> None:
    fp = idempotency_service.fingerprint
    assert fp("post", "/a", "", b"") == fp("POST", "/a", "", b"")


def test_the_fingerprint_does_not_normalise_the_body() -> None:
    fp = idempotency_service.fingerprint
    assert fp("POST", "/a", "", b'{"a":1,"b":2}') != fp("POST", "/a", "", b'{"b":2,"a":1}')


def test_a_session_caller_cannot_reserve_a_slot() -> None:
    with pytest.raises(ValidationFailed) as raised:
        idempotency_service.require_api_key(None, "some-key")
    assert raised.value.code == "idempotency_unsupported"

    assert idempotency_service.require_api_key(None, None) is None


async def test_the_sweep_deletes_expired_rows_and_leaves_live_ones(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    key = await _api_key(client, token)
    document_id = await _document(client, key)
    await client.post(_index_path(document_id), headers=_keyed(key, "still-live"))

    async with management_session() as session:
        live = await session.scalar(select(IdempotencyKey))
        session.add(
            IdempotencyKey(
                api_key_id=live.api_key_id,
                idem_key="long-gone",
                request_hash="whatever",
                response={"replayed": True},
                expires_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )

    async with management_session() as session:
        deleted = await idempotency_service.sweep_expired(session)

    assert deleted == 1

    async with pg.SessionLocal() as session:
        remaining = list(await session.scalars(select(IdempotencyKey.idem_key)))
    assert remaining == ["still-live"]

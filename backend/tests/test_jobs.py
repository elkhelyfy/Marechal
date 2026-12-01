import io
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.clients import s3
from app.core.config import settings
from app.core.tenancy import TenantContext
from app.db.enums import DocumentStatus, EnvironmentKind, JobStatus
from app.db.model.collection import Collection
from app.db.model.document import Document
from app.db.model.job import Job
from app.db.session import tenant_session
from app.services import collections as collections_service
from app.services import jobs as jobs_service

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


async def _env_id(client: AsyncClient, token: str, kind: str = "development") -> str:
    envs = (await client.get(f"{V1}/environments", headers=_auth(token))).json()["environments"]
    return next(e["id"] for e in envs if e["kind"] == kind)


async def _indexable(
    client: AsyncClient,
    token: str,
    *,
    collection: str = "reports",
    filename: str = "report.txt",
    content: bytes = TXT,
) -> str:
    created = await client.post(
        f"{V1}/collections?env=development", json={"name": collection}, headers=_auth(token)
    )
    assert created.status_code in (201, 409), created.text

    uploaded = await client.post(
        f"{V1}/collections/{collection}/documents?env=development",
        files={"file": (filename, io.BytesIO(content), "text/plain")},
        data={"processing_type": "basic"},
        headers=_auth(token),
    )
    assert uploaded.status_code == 201, uploaded.text
    return uploaded.json()["id"]


async def _enqueue(
    client: AsyncClient, token: str, document_id: str, *, collection: str = "reports"
) -> dict:
    response = await client.post(
        f"{V1}/collections/{collection}/documents/{document_id}/index?env=development",
        headers=_auth(token),
    )
    assert response.status_code == 202, response.text
    return response.json()


async def _job(client: AsyncClient, token: str, job_id: str) -> dict:
    response = await client.get(f"{V1}/jobs/{job_id}?env=development", headers=_auth(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_indexing_returns_a_job_id(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)

    body = await _enqueue(client, token, document_id)

    assert body["status"] == "queued"
    assert body["job_id"]
    assert body["id"] == document_id
    assert body["filename"] == "report.txt"


async def test_a_new_job_is_queued_with_one_item(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    job = await _job(client, token, job_id)

    assert job["status"] == "queued"
    assert job["kind"] == "index_upload"
    assert job["processing_type"] == "basic"
    assert (job["files_total"], job["files_indexed"], job["files_failed"]) == (1, 0, 0)
    assert job["files_partial"] == 0
    assert job["started_at"] is None
    assert job["finished_at"] is None

    assert len(job["items"]) == 1
    item = job["items"][0]
    assert item["document_id"] == document_id
    assert item["source_ref"] == "report.txt"
    assert item["status"] == "pending"
    assert item["attempts"] == 0


async def test_re_indexing_creates_a_second_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)

    first = (await _enqueue(client, token, document_id))["job_id"]

    item_id = (await _job(client, token, first))["items"][0]["id"]
    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))
    await _mark_indexed(_uuid(env), _uuid(document_id))

    second = (
        await client.post(
            f"{V1}/collections/reports/documents/{document_id}/index?env=development&force=true",
            headers=_auth(token),
        )
    ).json()["job_id"]

    assert second != first
    assert (await _job(client, token, first))["status"] == "completed"
    assert (await _job(client, token, second))["status"] == "queued"


def _uuid(value: str) -> UUID:
    return UUID(value)


async def _mark_indexed(env: UUID, document_id: UUID) -> None:
    async with tenant_session(env) as session:
        document = await session.get(Document, document_id)
        document.status = DocumentStatus.done


async def _job_row(env: UUID, job_id: UUID) -> Job:
    async with tenant_session(env) as session:
        return await session.get(Job, job_id)


async def _two_item_job(env: UUID, collection: str = "reports") -> tuple[UUID, UUID, UUID]:
    async with tenant_session(env) as session:
        org_id = (await session.scalars(select(Collection.org_id))).first()
        scope = TenantContext(org_id=org_id, env_id=env, kind=EnvironmentKind.development)
        collection_id = await collections_service.resolve_collection_id(
            session, scope, name=collection
        )
        job, items = await jobs_service.create_index_job(
            session,
            scope,
            collection_id=collection_id,
            items=[
                jobs_service.NewItem(source_ref="a.txt"),
                jobs_service.NewItem(source_ref="b.txt"),
            ],
        )
        return job.id, items[0].id, items[1].id


async def test_claiming_an_item_starts_the_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    claimed = await jobs_service.claim_item(_uuid(env), _uuid(item_id))

    assert claimed is not None
    assert claimed.attempts == 1

    job = await _job(client, token, job_id)
    assert job["status"] == "running"
    assert job["started_at"] is not None
    assert job["items"][0]["status"] == "running"
    assert job["items"][0]["attempts"] == 1


async def test_a_second_claim_counts_a_second_attempt(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    second = await jobs_service.claim_item(_uuid(env), _uuid(item_id))

    assert second is not None
    assert second.attempts == 2
    assert (await _job(client, token, job_id))["items"][0]["attempts"] == 2


async def test_a_succeeding_item_completes_the_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))

    job = await _job(client, token, job_id)
    assert job["status"] == "completed"
    assert (job["files_indexed"], job["files_failed"]) == (1, 0)
    assert job["files_partial"] == 0
    assert job["finished_at"] is not None
    assert job["progress_message"] == "1/1 files processed"
    assert job["items"][0]["status"] == "done"


async def test_a_job_whose_only_item_fails_is_failed_not_partial(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_failed(_uuid(env), _uuid(item_id), reason="RuntimeError: boom")

    job = await _job(client, token, job_id)
    assert job["status"] == "failed"
    assert (job["files_indexed"], job["files_failed"]) == (0, 1)
    assert job["items"][0]["status"] == "failed"
    assert job["items"][0]["error_reason"] == "RuntimeError: boom"


async def test_finishing_an_item_twice_does_not_double_count(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))

    job = await _job(client, token, job_id)
    assert job["files_indexed"] == 1
    assert job["status"] == "completed"


@pytest.mark.parametrize(
    ("indexed", "failed", "partial", "expected"),
    [
        (2, 0, 0, JobStatus.completed),
        (0, 2, 0, JobStatus.failed),
        (1, 1, 0, JobStatus.completed_with_failures),
        (0, 0, 1, JobStatus.completed_with_failures),
        (1, 0, 1, JobStatus.completed_with_failures),
    ],
)
def test_the_derivation_matrix(indexed: int, failed: int, partial: int, expected: JobStatus):
    job = Job(files_indexed=indexed, files_failed=failed, files_partial=partial)
    assert job.derive_terminal_status() is expected


async def test_a_single_partial_file_completes_with_failures(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id), reason="3 pages unreadable")

    body = await _job(client, token, job_id)
    assert body["status"] == "completed_with_failures"
    assert body["progress_message"] == "1/1 files processed, 1 partial"
    assert body["items"][0]["status"] == "done"
    assert body["items"][0]["error_reason"] == "3 pages unreadable"

    job = await _job_row(_uuid(env), _uuid(job_id))
    assert (job.files_indexed, job.files_partial, job.files_failed) == (0, 1, 0)


async def test_a_clean_and_a_partial_file_complete_with_failures(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    await _indexable(client, token)
    env = _uuid(await _env_id(client, token))
    job_id, first, second = await _two_item_job(env)

    await jobs_service.claim_item(env, first)
    await jobs_service.claim_item(env, second)
    await jobs_service.item_succeeded(env, first)
    await jobs_service.item_succeeded(env, second, reason="tables flattened")

    body = await _job(client, token, str(job_id))
    assert body["status"] == "completed_with_failures"
    assert body["progress_message"] == "2/2 files processed, 1 partial"

    job = await _job_row(env, job_id)
    assert (job.files_indexed, job.files_partial, job.files_failed) == (1, 1, 0)


async def test_the_progress_message_orders_failures_before_partials(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    await _indexable(client, token)
    env = _uuid(await _env_id(client, token))
    job_id, first, second = await _two_item_job(env)

    await jobs_service.claim_item(env, first)
    await jobs_service.claim_item(env, second)
    await jobs_service.item_failed(env, first, reason="unparseable")
    await jobs_service.item_succeeded(env, second, reason="tables flattened")

    body = await _job(client, token, str(job_id))
    assert body["status"] == "completed_with_failures"
    assert body["progress_message"] == "2/2 files processed, 1 failed, 1 partial"


async def test_a_mixed_job_is_completed_with_failures(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    await _indexable(client, token)
    env = _uuid(await _env_id(client, token))
    job_id, first, second = await _two_item_job(env)

    await jobs_service.claim_item(env, first)
    await jobs_service.claim_item(env, second)
    await jobs_service.item_succeeded(env, first)
    await jobs_service.item_failed(env, second, reason="unparseable")

    body = await _job(client, token, str(job_id))
    assert body["status"] == "completed_with_failures"
    assert (body["files_total"], body["files_indexed"], body["files_failed"]) == (2, 1, 1)
    assert body["files_partial"] == 0
    assert body["progress_message"] == "2/2 files processed, 1 failed"


async def test_the_job_is_not_finished_until_every_item_is(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    await _indexable(client, token)
    env = _uuid(await _env_id(client, token))
    job_id, first, _ = await _two_item_job(env)

    await jobs_service.claim_item(env, first)
    await jobs_service.item_succeeded(env, first)

    body = await _job(client, token, str(job_id))
    assert body["status"] == "running"
    assert body["finished_at"] is None
    assert body["progress_message"] == "1/2 files processed"


async def test_cancelling_a_queued_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    response = await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert response.json()["finished_at"] is not None

    job = await _job(client, token, job_id)
    assert job["items"][0]["status"] == "failed"
    assert job["items"][0]["error_reason"] == "cancelled"
    assert job["files_failed"] == 0


async def test_cancelling_releases_the_document(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))

    document = await client.get(
        f"{V1}/collections/reports/documents/{document_id}?env=development", headers=_auth(token)
    )
    assert document.json()["status"] == "pending"

    again = await _enqueue(client, token, document_id)
    assert again["job_id"] != job_id


async def test_the_worker_skips_a_cancelled_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))

    assert await jobs_service.claim_item(_uuid(env), _uuid(item_id)) is None


async def test_cancelling_twice_is_not_an_error(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    path = f"{V1}/jobs/{job_id}/cancel?env=development"

    assert (await client.post(path, headers=_auth(token))).status_code == 200
    second = await client.post(path, headers=_auth(token))
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "cancelled"


async def test_a_running_job_cannot_be_cancelled(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))

    response = await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "job_not_cancellable"


async def test_a_finished_job_cannot_be_cancelled(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await jobs_service.claim_item(_uuid(env), _uuid(item_id))
    await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))

    response = await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))
    assert response.status_code == 409, response.text


async def test_listing_jobs_newest_first(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    env = await _env_id(client, token)

    ids = []
    for name in ("a.txt", "b.txt", "c.txt"):
        document_id = await _indexable(client, token, filename=name, content=name.encode() * 20)
        job_id = (await _enqueue(client, token, document_id))["job_id"]
        ids.append(job_id)
        item_id = (await _job(client, token, job_id))["items"][0]["id"]
        await jobs_service.claim_item(_uuid(env), _uuid(item_id))
        await jobs_service.item_succeeded(_uuid(env), _uuid(item_id))
        await _mark_indexed(_uuid(env), _uuid(document_id))

    listed = await client.get(f"{V1}/jobs?env=development", headers=_auth(token))
    assert listed.status_code == 200, listed.text
    assert [j["id"] for j in listed.json()["jobs"]] == list(reversed(ids))
    assert listed.json()["next_cursor"] is None


async def test_listing_filters_by_status(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    await _enqueue(client, token, document_id)

    queued = await client.get(f"{V1}/jobs?env=development&status=queued", headers=_auth(token))
    completed = await client.get(
        f"{V1}/jobs?env=development&status=completed", headers=_auth(token)
    )

    assert len(queued.json()["jobs"]) == 1
    assert completed.json()["jobs"] == []


async def test_a_job_is_invisible_from_another_environment(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    response = await client.get(f"{V1}/jobs/{job_id}?env=production", headers=_auth(token))
    assert response.status_code == 404, response.text


async def test_a_key_can_read_its_own_job(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    key = (
        await client.post(f"{V1}/keys", json={"env": "development"}, headers=_auth(token))
    ).json()["api_key"]

    response = await client.get(f"{API}/jobs/{job_id}", headers=_auth(key))
    assert response.status_code == 200, response.text
    assert response.json()["id"] == job_id
    assert len(response.json()["items"]) == 1


async def test_a_production_key_cannot_read_a_development_job(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    document_id = await _indexable(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]

    key = (
        await client.post(f"{V1}/keys", json={"env": "production"}, headers=_auth(token))
    ).json()["api_key"]

    response = await client.get(f"{API}/jobs/{job_id}", headers=_auth(key))
    assert response.status_code == 404, response.text


async def test_the_public_plane_has_no_cancel_and_no_list(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = (
        await client.post(f"{V1}/keys", json={"env": "development"}, headers=_auth(token))
    ).json()["api_key"]

    assert (await client.get(f"{API}/jobs", headers=_auth(key))).status_code == 404


async def test_the_task_fails_the_item_when_the_document_is_gone(
    client: AsyncClient, db_clean
) -> None:
    from app.worker import index_document_task

    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    deleted = await client.delete(
        f"{V1}/collections/reports/documents/{document_id}?env=development", headers=_auth(token)
    )
    assert deleted.status_code == 204, deleted.text

    result = await index_document_task({"job_try": 1, "max_tries": 2}, document_id, env, item_id)

    assert result["status"] == "skipped"
    job = await _job(client, token, job_id)
    assert job["status"] == "failed"
    assert job["files_failed"] == 1
    assert "is gone" in job["items"][0]["error_reason"]


async def test_the_task_does_no_work_for_a_cancelled_job(client: AsyncClient, db_clean) -> None:
    from app.worker import index_document_task

    token = await _signup(client)
    document_id = await _indexable(client, token)
    env = await _env_id(client, token)
    job_id = (await _enqueue(client, token, document_id))["job_id"]
    item_id = (await _job(client, token, job_id))["items"][0]["id"]

    await client.post(f"{V1}/jobs/{job_id}/cancel?env=development", headers=_auth(token))

    result = await index_document_task({"job_try": 1, "max_tries": 2}, document_id, env, item_id)

    assert result["status"] == "skipped"
    assert (await _job(client, token, job_id))["status"] == "cancelled"

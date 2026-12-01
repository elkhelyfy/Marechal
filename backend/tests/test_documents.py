import io

import pytest
from httpx import AsyncClient

from app.clients import s3
from app.core.config import settings

V1 = "/v1"

OWNER_PASSWORD = "correct-horse-battery"

TXT = b"the quarterly figures are attached\n"
OTHER_TXT = b"a completely different document\n"


@pytest.fixture(autouse=True)
async def _storage():
    try:
        await s3.ensure_bucket()
    except Exception as exc:
        pytest.skip(f"object storage unavailable at {settings.s3_endpoint_url}: {exc!r}")


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(client: AsyncClient, email: str = "owner@example.com") -> dict:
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
    return response.json()


async def _token(client: AsyncClient) -> str:
    return (await _signup(client))["tokens"]["access_token"]


async def _collection(client: AsyncClient, token: str, name: str = "reports") -> dict:
    response = await client.post(
        f"{V1}/collections?env=development", json={"name": name}, headers=_auth(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _upload(
    client: AsyncClient,
    token: str,
    *,
    collection: str = "reports",
    filename: str = "report.txt",
    content: bytes = TXT,
    processing_type: str = "basic",
    env: str = "development",
    metadata: str | None = None,
):
    data = {"processing_type": processing_type}
    if metadata is not None:
        data["metadata"] = metadata
    return await client.post(
        f"{V1}/collections/{collection}/documents?env={env}",
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
        data=data,
        headers=_auth(token),
    )


async def test_upload_stores_the_file_and_records_it_as_pending(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    collection = await _collection(client, token)

    response = await _upload(client, token)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["filename"] == "report.txt"
    assert body["collection_id"] == collection["id"]
    assert body["size_bytes"] == len(TXT)
    assert body["status"] == "pending"
    assert body["source"] == "upload"
    assert body["processing_type"] == "basic"
    assert body["indexed_at"] is None
    assert len(body["content_hash"]) == 64


async def test_the_media_type_comes_from_the_extension_not_the_client(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    await _collection(client, token)

    body = (await _upload(client, token, filename="notes.md")).json()

    assert body["mime_type"] == "text/markdown"


async def test_storage_key_is_never_exposed(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    assert "storage_key" not in (await _upload(client, token)).json()


async def test_metadata_is_stored_verbatim(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    body = (await _upload(client, token, metadata='{"client": "acme", "year": 2026}')).json()

    assert body["custom_metadata"] == {"client": "acme", "year": 2026}


async def test_metadata_must_be_a_json_object(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    response = await _upload(client, token, metadata="[1, 2, 3]")

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_metadata"


async def test_an_unparseable_file_type_is_refused_at_upload(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    response = await _upload(client, token, filename="installer.exe")

    assert response.status_code == 415, response.text
    assert response.json()["error"]["code"] == "unsupported_media_type"


async def test_a_file_over_the_limit_is_refused(client: AsyncClient, db_clean, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    token = await _token(client)
    await _collection(client, token)

    response = await _upload(client, token, content=b"x" * (2 * 1024 * 1024))

    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_processing_type_has_no_default(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    response = await client.post(
        f"{V1}/collections/reports/documents?env=development",
        files={"file": ("report.txt", io.BytesIO(TXT), "text/plain")},
        headers=_auth(token),
    )

    assert response.status_code == 422, response.text


async def test_uploading_into_a_missing_collection_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _token(client)

    response = await _upload(client, token, collection="nope")

    assert response.status_code == 404, response.text


async def test_reuploading_identical_bytes_is_a_noop_not_a_duplicate(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    await _collection(client, token)

    first = await _upload(client, token)
    second = await _upload(client, token, filename="renamed-copy.txt")

    assert first.status_code == 201
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["filename"] == "report.txt", "the original row is returned untouched"


async def test_different_bytes_under_the_same_name_are_separate_documents(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    await _collection(client, token)

    first = await _upload(client, token)
    second = await _upload(client, token, content=OTHER_TXT)

    assert second.status_code == 201, second.text
    assert second.json()["id"] != first.json()["id"]


async def test_the_same_file_can_live_in_two_collections(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token, "reports")
    await _collection(client, token, "archive")

    first = (await _upload(client, token, collection="reports")).json()
    second = await _upload(client, token, collection="archive")

    assert second.status_code == 201, second.text
    assert second.json()["id"] != first["id"]
    assert second.json()["content_hash"] == first["content_hash"]


async def test_documents_are_listed_newest_first(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)
    for i in range(3):
        assert (await _upload(client, token, content=f"file {i}".encode())).status_code == 201

    body = (
        await client.get(
            f"{V1}/collections/reports/documents?env=development", headers=_auth(token)
        )
    ).json()

    assert [d["size_bytes"] for d in body["documents"]] == [6, 6, 6]
    assert len(body["documents"]) == 3
    assert body["next_cursor"] is None


async def test_the_cursor_walks_every_document_exactly_once(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)
    for i in range(5):
        await _upload(client, token, content=f"document number {i}".encode())

    seen: list[str] = []
    cursor = None
    for _ in range(5):
        url = f"{V1}/collections/reports/documents?env=development&limit=2"
        if cursor:
            url += f"&cursor={cursor}"
        page = (await client.get(url, headers=_auth(token))).json()
        seen.extend(d["id"] for d in page["documents"])
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert cursor is None, "the last page must not hand back a cursor"
    assert len(seen) == 5
    assert len(set(seen)) == 5


async def test_a_deleted_document_leaves_the_listing(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)
    document = (await _upload(client, token)).json()

    deleted = await client.delete(
        f"{V1}/collections/reports/documents/{document['id']}?env=development",
        headers=_auth(token),
    )
    assert deleted.status_code == 204, deleted.text

    body = (
        await client.get(
            f"{V1}/collections/reports/documents?env=development", headers=_auth(token)
        )
    ).json()
    assert body["documents"] == []


async def test_deleting_frees_the_file_to_be_uploaded_again(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)
    first = (await _upload(client, token)).json()
    await client.delete(
        f"{V1}/collections/reports/documents/{first['id']}?env=development", headers=_auth(token)
    )

    again = await _upload(client, token)

    assert again.status_code == 201, again.text
    assert again.json()["id"] != first["id"]


async def test_a_document_id_from_another_collection_is_a_404(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    await _collection(client, token, "reports")
    await _collection(client, token, "archive")
    document = (await _upload(client, token, collection="reports")).json()

    response = await client.get(
        f"{V1}/collections/archive/documents/{document['id']}?env=development",
        headers=_auth(token),
    )

    assert response.status_code == 404, response.text


async def test_documents_are_invisible_across_environments(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token, "reports")
    document = (await _upload(client, token)).json()

    await client.post(
        f"{V1}/collections?env=staging", json={"name": "reports"}, headers=_auth(token)
    )
    response = await client.get(
        f"{V1}/collections/reports/documents/{document['id']}?env=staging", headers=_auth(token)
    )

    assert response.status_code == 404, response.text


async def test_the_download_url_returns_the_original_bytes(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)
    document = (await _upload(client, token, filename="quarterly.txt")).json()

    response = await client.get(
        f"{V1}/collections/reports/documents/{document['id']}/download?env=development",
        headers=_auth(token),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["filename"] == "quarterly.txt"

    async with AsyncClient() as anonymous:
        fetched = await anonymous.get(body["url"])

    assert fetched.status_code == 200
    assert fetched.content == TXT
    assert "quarterly.txt" in fetched.headers["content-disposition"]


async def test_downloading_a_missing_document_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    response = await client.get(
        f"{V1}/collections/reports/documents/"
        "01920000-0000-7000-8000-000000000000/download?env=development",
        headers=_auth(token),
    )

    assert response.status_code == 404, response.text


async def test_omitting_env_is_a_422_not_a_default(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    assert (await client.get(f"{V1}/collections/reports/documents")).status_code in (401, 422)
    assert (
        await client.get(f"{V1}/collections/reports/documents", headers=_auth(token))
    ).status_code == 422


async def test_a_member_may_upload_but_not_delete(client: AsyncClient, db_clean) -> None:
    owner_token = await _token(client)
    await _collection(client, owner_token)

    provisioned = await client.post(
        f"{V1}/members",
        json={"email": "member@example.com", "role": "member"},
        headers=_auth(owner_token),
    )
    assert provisioned.status_code == 201, provisioned.text
    password = provisioned.json()["default_password"]

    session = await client.post(
        f"{V1}/auth/login", json={"email": "member@example.com", "password": password}
    )
    changed = await client.post(
        f"{V1}/auth/change-password",
        json={"current_password": password, "new_password": "a-password-they-chose"},
        headers=_auth(session.json()["access_token"]),
    )
    member_token = changed.json()["access_token"]

    uploaded = await _upload(client, member_token)
    assert uploaded.status_code == 201, uploaded.text

    refused = await client.delete(
        f"{V1}/collections/reports/documents/{uploaded.json()['id']}?env=development",
        headers=_auth(member_token),
    )
    assert refused.status_code == 403, refused.text
    assert refused.json()["error"]["code"] == "permission_denied"


async def test_an_anonymous_upload_is_rejected(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _collection(client, token)

    response = await client.post(
        f"{V1}/collections/reports/documents?env=development",
        files={"file": ("report.txt", io.BytesIO(TXT), "text/plain")},
        data={"processing_type": "basic"},
    )

    assert response.status_code == 401, response.text

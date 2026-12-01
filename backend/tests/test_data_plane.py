import io

import pytest
from httpx import AsyncClient

from app.clients import s3
from app.core.config import settings

V1 = "/v1"
API = "/api/v1"

OWNER_PASSWORD = "correct-horse-battery"

TXT = b"the termination notice period is sixty days\n"
OTHER_TXT = b"an entirely unrelated document\n"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(
    client: AsyncClient, email: str = "owner@example.com", org: str = "Acme Consulting"
) -> str:
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": email, "password": OWNER_PASSWORD, "org_name": org, "name": "Owner"},
    )
    assert response.status_code == 201, response.text
    return response.json()["tokens"]["access_token"]


async def _mint(
    client: AsyncClient,
    token: str,
    *,
    env: str = "development",
    scopes: list[str] | None = None,
) -> dict:
    body: dict = {"env": env}
    if scopes is not None:
        body["scopes"] = scopes
    response = await client.post(f"{V1}/keys", json=body, headers=_auth(token))
    assert response.status_code == 201, response.text
    return response.json()


async def _full_key(client: AsyncClient, token: str, **kwargs) -> str:
    return (await _mint(client, token, **kwargs))["api_key"]


async def _put(client: AsyncClient, key: str, name: str = "contracts", **body) -> dict:
    response = await client.put(f"{API}/collections/{name}", json=body, headers=_auth(key))
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.fixture
async def storage():
    try:
        await s3.ensure_bucket()
    except Exception as exc:
        pytest.skip(f"object storage unavailable at {settings.s3_endpoint_url}: {exc!r}")


async def _upload(
    client: AsyncClient,
    key: str,
    *,
    collection: str = "contracts",
    filename: str = "msa-2026.txt",
    content: bytes = TXT,
    processing_type: str | None = "basic",
    metadata: str | None = None,
):
    data: dict[str, str] = {}
    if processing_type is not None:
        data["processing_type"] = processing_type
    if metadata is not None:
        data["metadata"] = metadata
    return await client.post(
        f"{API}/collections/{collection}/documents",
        files={"file": (filename, io.BytesIO(content), "text/plain")},
        data=data,
        headers=_auth(key),
    )


async def test_no_credential_is_a_401(client: AsyncClient, db_clean) -> None:
    response = await client.get(f"{API}/collections")
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "missing_credentials"


@pytest.mark.parametrize(
    "presented",
    [
        "garbage",
        "mar_dev",
        "mar_dev_",
        "mar_dev_thisisnotarealsecretatall",
    ],
    ids=["unstructured", "two-segments", "empty-secret", "well-formed-but-unknown"],
)
async def test_a_bad_key_is_always_the_same_401(
    client: AsyncClient, db_clean, presented: str
) -> None:
    response = await client.get(f"{API}/collections", headers=_auth(presented))
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_a_revoked_key_stops_working(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    minted = await _mint(client, token)

    live = await client.get(f"{API}/collections", headers=_auth(minted["api_key"]))
    assert live.status_code == 200, live.text

    revoked = await client.delete(f"{V1}/keys/{minted['key_id']}", headers=_auth(token))
    assert revoked.status_code in (200, 204), revoked.text

    response = await client.get(f"{API}/collections", headers=_auth(minted["api_key"]))
    assert response.status_code == 401, response.text


async def test_a_session_token_is_not_a_data_plane_credential(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    response = await client.get(f"{API}/collections", headers=_auth(token))
    assert response.status_code == 401, response.text


async def test_an_api_key_is_not_a_management_credential(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token)

    response = await client.get(f"{V1}/keys", headers=_auth(key))
    assert response.status_code == 401, response.text


async def test_the_default_scopes_cannot_create_a_collection(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token)

    response = await client.put(f"{API}/collections/contracts", json={}, headers=_auth(key))
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "permission_denied"


async def test_the_default_scopes_cannot_delete_a_collection(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    manager = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, manager)

    limited = await _full_key(client, token)
    response = await client.delete(f"{API}/collections/contracts", headers=_auth(limited))
    assert response.status_code == 403, response.text


async def test_a_query_only_key_cannot_upload(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    await _put(client, await _full_key(client, token, scopes=["query", "index", "manage"]))

    reader = await _full_key(client, token, scopes=["query"])
    response = await _upload(client, reader)
    assert response.status_code == 403, response.text


async def test_an_index_only_key_cannot_query(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    await _put(client, await _full_key(client, token, scopes=["query", "index", "manage"]))

    writer = await _full_key(client, token, scopes=["index"])
    response = await client.post(
        f"{API}/collections/contracts/query", json={"question": "anything"}, headers=_auth(writer)
    )
    assert response.status_code == 403, response.text


async def test_reading_a_collection_needs_only_query(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    await _put(client, await _full_key(client, token, scopes=["query", "index", "manage"]))

    reader = await _full_key(client, token, scopes=["query"])
    response = await client.get(f"{API}/collections/contracts", headers=_auth(reader))
    assert response.status_code == 200, response.text


async def test_put_creates_with_201(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])

    response = await client.put(
        f"{API}/collections/contracts",
        json={"title": "Signed contracts", "description": "Countersigned PDFs."},
        headers=_auth(key),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "contracts"
    assert body["title"] == "Signed contracts"
    assert body["document_count"] == 0


async def test_put_again_is_200_and_the_same_collection(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])

    first = await client.put(f"{API}/collections/contracts", json={}, headers=_auth(key))
    second = await client.put(f"{API}/collections/contracts", json={}, headers=_auth(key))

    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]


async def test_put_does_not_overwrite_an_existing_title(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])

    await _put(client, key, title="Signed contracts")
    again = await _put(client, key, title="Something else entirely")

    assert again["title"] == "Signed contracts"


async def test_put_with_an_empty_body_is_valid(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])

    response = await client.put(f"{API}/collections/contracts", json={}, headers=_auth(key))
    assert response.status_code == 201, response.text
    assert response.json()["title"] is None


async def test_put_rejects_a_name_the_check_constraint_would_reject(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])

    response = await client.put(f"{API}/collections/Not A Slug", json={}, headers=_auth(key))
    assert response.status_code == 422, response.text


async def test_patch_edits_where_put_does_not(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key, title="Signed contracts")

    response = await client.patch(
        f"{API}/collections/contracts", json={"title": "Executed contracts"}, headers=_auth(key)
    )
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Executed contracts"


async def test_an_explicit_null_clears_a_title(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key, title="Signed contracts")

    response = await client.patch(
        f"{API}/collections/contracts", json={"title": None}, headers=_auth(key)
    )
    assert response.status_code == 200, response.text
    assert response.json()["title"] is None


async def test_delete_then_read_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    assert (
        await client.delete(f"{API}/collections/contracts", headers=_auth(key))
    ).status_code == 204

    response = await client.get(f"{API}/collections/contracts", headers=_auth(key))
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"


async def test_a_production_key_cannot_see_a_development_collection(
    client: AsyncClient, db_clean
) -> None:
    token = await _signup(client)
    dev = await _full_key(client, token, env="development", scopes=["query", "index", "manage"])
    prod = await _full_key(client, token, env="production", scopes=["query", "index", "manage"])

    await _put(client, dev)

    response = await client.get(f"{API}/collections/contracts", headers=_auth(prod))
    assert response.status_code == 404, response.text


async def test_the_same_name_is_free_in_every_environment(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    dev = await _full_key(client, token, env="development", scopes=["query", "index", "manage"])
    prod = await _full_key(client, token, env="production", scopes=["query", "index", "manage"])

    a = await _put(client, dev)
    b = await _put(client, prod)

    assert a["name"] == b["name"] == "contracts"
    assert a["id"] != b["id"]


async def test_the_list_shows_only_this_keys_environment(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    dev = await _full_key(client, token, env="development", scopes=["query", "index", "manage"])
    prod = await _full_key(client, token, env="production", scopes=["query", "index", "manage"])

    await _put(client, dev, "contracts")
    await _put(client, prod, "invoices")

    listed = (await client.get(f"{API}/collections", headers=_auth(dev))).json()["collections"]
    assert [c["name"] for c in listed] == ["contracts"]


async def test_a_key_cannot_reach_another_organizations_collection(
    client: AsyncClient, db_clean
) -> None:
    token_a = await _signup(client, email="a@example.com", org="Acme")
    token_b = await _signup(client, email="b@example.com", org="Initech")

    key_a = await _full_key(client, token_a, scopes=["query", "index", "manage"])
    key_b = await _full_key(client, token_b, scopes=["query", "index", "manage"])

    await _put(client, key_a, "contracts")

    response = await client.get(f"{API}/collections/contracts", headers=_auth(key_b))
    assert response.status_code == 404, response.text


async def test_upload_lands_as_pending_and_is_not_indexed(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    response = await _upload(client, key)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["indexed_at"] is None
    assert body["processing_type"] == "basic"
    assert body["source"] == "upload"


async def test_processing_type_has_no_default(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    response = await _upload(client, key, processing_type=None)
    assert response.status_code == 422, response.text


async def test_reuploading_identical_bytes_is_a_200_no_op(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    first = await _upload(client, key)
    second = await _upload(client, key)

    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]


async def test_metadata_is_stored_verbatim(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    response = await _upload(client, key, metadata='{"counterparty": "Initech", "year": 2026}')
    assert response.status_code == 201, response.text
    assert response.json()["custom_metadata"] == {"counterparty": "Initech", "year": 2026}


async def test_metadata_must_be_a_json_object(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    response = await _upload(client, key, metadata="[1, 2, 3]")
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_metadata"


async def test_documents_list_and_read_back(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)
    uploaded = (await _upload(client, key)).json()

    listed = await client.get(f"{API}/collections/contracts/documents", headers=_auth(key))
    assert listed.status_code == 200, listed.text
    assert [d["id"] for d in listed.json()["documents"]] == [uploaded["id"]]
    assert listed.json()["next_cursor"] is None

    one = await client.get(
        f"{API}/collections/contracts/documents/{uploaded['id']}", headers=_auth(key)
    )
    assert one.status_code == 200, one.text
    assert one.json()["filename"] == "msa-2026.txt"


async def test_a_document_id_from_another_collection_is_a_404(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key, "contracts")
    await _put(client, key, "invoices")

    document = (await _upload(client, key, collection="contracts")).json()

    response = await client.get(
        f"{API}/collections/invoices/documents/{document['id']}", headers=_auth(key)
    )
    assert response.status_code == 404, response.text


async def test_download_returns_a_signed_url_and_its_expiry(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)
    document = (await _upload(client, key)).json()

    response = await client.get(
        f"{API}/collections/contracts/documents/{document['id']}/download", headers=_auth(key)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["filename"] == "msa-2026.txt"
    assert body["url"].startswith("http")
    assert body["expires_at"] is not None


async def test_deleting_a_document_frees_its_content_hash(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)
    document = (await _upload(client, key)).json()

    deleted = await client.delete(
        f"{API}/collections/contracts/documents/{document['id']}", headers=_auth(key)
    )
    assert deleted.status_code == 204, deleted.text

    again = await _upload(client, key)
    assert again.status_code == 201, again.text
    assert again.json()["id"] != document["id"]


async def test_indexing_queues_the_document_with_202(
    client: AsyncClient, db_clean, storage
) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)
    document = (await _upload(client, key)).json()

    response = await client.post(
        f"{API}/collections/contracts/documents/{document['id']}/index", headers=_auth(key)
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "queued"


async def test_queueing_a_document_twice_is_a_409(client: AsyncClient, db_clean, storage) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)
    document = (await _upload(client, key)).json()
    path = f"{API}/collections/contracts/documents/{document['id']}/index"

    assert (await client.post(path, headers=_auth(key))).status_code == 202

    response = await client.post(path, headers=_auth(key))
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "index_in_flight"


async def test_querying_an_unknown_collection_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token)

    response = await client.post(
        f"{API}/collections/nope/query", json={"question": "anything"}, headers=_auth(key)
    )
    assert response.status_code == 404, response.text


async def test_a_blank_question_is_a_422(client: AsyncClient, db_clean) -> None:
    token = await _signup(client)
    key = await _full_key(client, token, scopes=["query", "index", "manage"])
    await _put(client, key)

    response = await client.post(
        f"{API}/collections/contracts/query", json={"question": "   "}, headers=_auth(key)
    )
    assert response.status_code == 422, response.text

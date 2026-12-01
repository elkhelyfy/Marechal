from httpx import AsyncClient

V1 = "/v1"

OWNER_PASSWORD = "correct-horse-battery"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(
    client: AsyncClient, email: str = "owner@example.com", org: str = "Acme Consulting"
) -> dict:
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": email, "password": OWNER_PASSWORD, "org_name": org, "name": "Owner"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _token(client: AsyncClient) -> str:
    return (await _signup(client))["tokens"]["access_token"]


async def _create(
    client: AsyncClient, token: str, name: str, env: str = "development", **extra
) -> dict:
    response = await client.post(
        f"{V1}/collections?env={env}", json={"name": name, **extra}, headers=_auth(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_omitting_env_is_a_422_not_a_default(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.get(f"{V1}/collections", headers=_auth(token))

    assert response.status_code == 422, response.text


async def test_an_unknown_env_is_rejected(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.get(f"{V1}/collections?env=prod", headers=_auth(token))
    assert response.status_code == 422


async def test_a_new_collection_starts_empty(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    body = await _create(client, token, "handbook", title="Employee Handbook")

    assert body["name"] == "handbook"
    assert body["title"] == "Employee Handbook"
    assert body["document_count"] == 0
    assert body["parser_id"] is None


async def test_a_created_collection_is_listed(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    response = await client.get(f"{V1}/collections?env=development", headers=_auth(token))
    assert response.status_code == 200, response.text
    names = [c["name"] for c in response.json()["collections"]]
    assert names == ["handbook"]


async def test_a_collection_is_addressable_by_name(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    response = await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    assert response.status_code == 200
    assert response.json()["name"] == "handbook"


async def test_a_missing_collection_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.get(f"{V1}/collections/nope?env=development", headers=_auth(token))
    assert response.status_code == 404


async def test_an_uppercase_name_is_rejected_before_the_database(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    response = await client.post(
        f"{V1}/collections?env=development", json={"name": "Handbook"}, headers=_auth(token)
    )
    assert response.status_code == 422


async def test_a_duplicate_name_in_one_environment_conflicts(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    response = await client.post(
        f"{V1}/collections?env=development", json={"name": "handbook"}, headers=_auth(token)
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "collection_exists"


async def test_collections_are_invisible_across_environments(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", env="development")

    staging = await client.get(f"{V1}/collections?env=staging", headers=_auth(token))
    assert staging.status_code == 200
    assert staging.json()["collections"] == []

    development = await client.get(f"{V1}/collections?env=development", headers=_auth(token))
    assert len(development.json()["collections"]) == 1


async def test_the_same_name_may_exist_in_two_environments(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    in_dev = await _create(client, token, "handbook", env="development")
    in_staging = await _create(client, token, "handbook", env="staging")

    assert in_dev["id"] != in_staging["id"]
    assert in_dev["name"] == in_staging["name"] == "handbook"


async def test_collections_are_invisible_across_organizations(
    client: AsyncClient, db_clean
) -> None:
    victim = await _signup(client)
    attacker = await _signup(client, email="attacker@example.com", org="Attacker Inc")

    await _create(client, victim["tokens"]["access_token"], "secrets")

    response = await client.get(
        f"{V1}/collections?env=development", headers=_auth(attacker["tokens"]["access_token"])
    )
    assert response.status_code == 200
    assert response.json()["collections"] == []


async def test_the_title_is_editable(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", title="Old")

    response = await client.patch(
        f"{V1}/collections/handbook?env=development",
        json={"title": "New"},
        headers=_auth(token),
    )
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "New"


async def test_an_explicit_null_clears_the_title(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", title="Doomed")

    response = await client.patch(
        f"{V1}/collections/handbook?env=development",
        json={"title": None},
        headers=_auth(token),
    )
    assert response.status_code == 200
    assert response.json()["title"] is None


async def test_an_omitted_field_is_left_alone(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", title="Kept", description="Old")

    response = await client.patch(
        f"{V1}/collections/handbook?env=development",
        json={"description": "New"},
        headers=_auth(token),
    )
    body = response.json()
    assert body["title"] == "Kept"
    assert body["description"] == "New"


async def test_name_cannot_be_changed(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    await client.patch(
        f"{V1}/collections/handbook?env=development",
        json={"name": "renamed"},
        headers=_auth(token),
    )

    assert (
        await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 200
    assert (
        await client.get(f"{V1}/collections/renamed?env=development", headers=_auth(token))
    ).status_code == 404


async def test_deleting_hides_the_collection(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    assert (
        await client.delete(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 204

    assert (
        await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 404
    listed = (await client.get(f"{V1}/collections?env=development", headers=_auth(token))).json()[
        "collections"
    ]
    assert listed == []


async def test_deleting_frees_the_name_for_reuse(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    first = await _create(client, token, "handbook")
    await client.delete(f"{V1}/collections/handbook?env=development", headers=_auth(token))

    second = await _create(client, token, "handbook")
    assert second["id"] != first["id"], "a new row, not the resurrected one"


async def test_deleting_twice_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")
    await client.delete(f"{V1}/collections/handbook?env=development", headers=_auth(token))

    again = await client.delete(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    assert again.status_code == 404


async def _promote(client: AsyncClient, token: str, name: str, *, frm: str, to: str):
    return await client.post(
        f"{V1}/collections/{name}/promote?env={frm}",
        json={"target": to},
        headers=_auth(token),
    )


async def test_promoting_moves_the_collection(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    created = await _create(client, token, "handbook", title="Employee Handbook")

    response = await _promote(client, token, "handbook", frm="development", to="staging")
    assert response.status_code == 200, response.text
    assert response.json()["id"] == created["id"], "the id survives, so issued URLs do"

    assert (
        await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 404
    landed = await client.get(f"{V1}/collections/handbook?env=staging", headers=_auth(token))
    assert landed.status_code == 200
    assert landed.json()["title"] == "Employee Handbook"


async def test_promotion_is_reversible(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")
    await _promote(client, token, "handbook", frm="development", to="production")

    back = await _promote(client, token, "handbook", frm="production", to="development")
    assert back.status_code == 200, back.text

    assert (
        await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 200
    assert (
        await client.get(f"{V1}/collections/handbook?env=production", headers=_auth(token))
    ).status_code == 404


async def test_promoting_to_the_current_environment_is_rejected(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    response = await _promote(client, token, "handbook", frm="development", to="development")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "same_environment"


async def test_promoting_onto_a_taken_name_conflicts(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", env="development")
    await _create(client, token, "handbook", env="staging")

    response = await _promote(client, token, "handbook", frm="development", to="staging")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "collection_exists"

    assert (
        await client.get(f"{V1}/collections/handbook?env=development", headers=_auth(token))
    ).status_code == 200, "the failed move must not have half-happened"


async def test_a_deleted_name_on_the_far_side_does_not_block(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook", env="staging")
    await client.delete(f"{V1}/collections/handbook?env=staging", headers=_auth(token))
    await _create(client, token, "handbook", env="development")

    response = await _promote(client, token, "handbook", frm="development", to="staging")
    assert response.status_code == 200, response.text


async def test_promoting_a_missing_collection_is_a_404(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await _promote(client, token, "nope", frm="development", to="staging")
    assert response.status_code == 404


async def test_an_unknown_target_is_rejected(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _create(client, token, "handbook")

    response = await _promote(client, token, "handbook", frm="development", to="prod")
    assert response.status_code == 422


async def test_promotion_does_not_cross_organizations(client: AsyncClient, db_clean) -> None:
    victim = await _signup(client)
    attacker = await _signup(client, email="attacker@example.com", org="Attacker Inc")
    await _create(client, victim["tokens"]["access_token"], "secrets")

    response = await _promote(
        client, attacker["tokens"]["access_token"], "secrets", frm="development", to="staging"
    )
    assert response.status_code == 404

    still_there = await client.get(
        f"{V1}/collections/secrets?env=development",
        headers=_auth(victim["tokens"]["access_token"]),
    )
    assert still_there.status_code == 200


async def _member_token(client: AsyncClient, owner_token: str) -> str:
    provisioned = await client.post(
        f"{V1}/members",
        json={"email": "member@example.com", "role": "member"},
        headers=_auth(owner_token),
    )
    password = provisioned.json()["default_password"]
    session = (
        await client.post(
            f"{V1}/auth/login", json={"email": "member@example.com", "password": password}
        )
    ).json()
    changed = await client.post(
        f"{V1}/auth/change-password",
        json={"current_password": password, "new_password": "a-brand-new-password"},
        headers=_auth(session["access_token"]),
    )
    return changed.json()["access_token"]


async def test_a_member_can_read_but_not_create(client: AsyncClient, db_clean) -> None:
    owner = await _token(client)
    await _create(client, owner, "handbook")
    member = await _member_token(client, owner)

    readable = await client.get(f"{V1}/collections?env=development", headers=_auth(member))
    assert readable.status_code == 200
    assert len(readable.json()["collections"]) == 1

    created = await client.post(
        f"{V1}/collections?env=development", json={"name": "nope"}, headers=_auth(member)
    )
    assert created.status_code == 403


async def test_a_member_cannot_delete(client: AsyncClient, db_clean) -> None:
    owner = await _token(client)
    await _create(client, owner, "handbook")
    member = await _member_token(client, owner)

    response = await client.delete(
        f"{V1}/collections/handbook?env=development", headers=_auth(member)
    )
    assert response.status_code == 403


async def test_a_member_cannot_promote(client: AsyncClient, db_clean) -> None:
    owner = await _token(client)
    await _create(client, owner, "handbook")
    member = await _member_token(client, owner)

    response = await _promote(client, member, "handbook", frm="development", to="staging")
    assert response.status_code == 403

from httpx import AsyncClient

V1 = "/v1"

OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "correct-horse-battery"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(
    client: AsyncClient, email: str = OWNER_EMAIL, org: str = "Acme Consulting"
) -> dict:
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": email, "password": OWNER_PASSWORD, "org_name": org, "name": "Owner"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _token(client: AsyncClient) -> str:
    return (await _signup(client))["tokens"]["access_token"]


async def _mint(client: AsyncClient, token: str, env: str = "development", **extra) -> dict:
    response = await client.post(f"{V1}/keys", json={"env": env, **extra}, headers=_auth(token))
    assert response.status_code == 201, response.text
    return response.json()


async def test_signup_provisions_all_three_environments(client: AsyncClient, db_clean) -> None:
    token = (await _signup(client))["tokens"]["access_token"]
    response = await client.get(f"{V1}/environments", headers=_auth(token))

    assert response.status_code == 200, response.text
    envs = response.json()["environments"]
    assert [e["kind"] for e in envs] == ["development", "staging", "production"]
    assert len({e["id"] for e in envs}) == 3


async def test_environments_cannot_be_created_over_the_api(client: AsyncClient, db_clean) -> None:
    token = (await _signup(client))["tokens"]["access_token"]
    response = await client.post(
        f"{V1}/environments", json={"kind": "development"}, headers=_auth(token)
    )

    assert response.status_code == 405, response.text


async def test_environment_scoped_routes_work_immediately_after_signup(
    client: AsyncClient, db_clean
) -> None:
    token = (await _signup(client))["tokens"]["access_token"]
    response = await client.get(f"{V1}/collections?env=production", headers=_auth(token))

    assert response.status_code == 200, response.text


async def test_environments_are_scoped_to_the_callers_org(client: AsyncClient, db_clean) -> None:
    first = await _signup(client)
    second = await _signup(client, email="other@example.com", org="Other Co")

    a = await client.get(f"{V1}/environments", headers=_auth(first["tokens"]["access_token"]))
    b = await client.get(f"{V1}/environments", headers=_auth(second["tokens"]["access_token"]))

    ids_a = {e["id"] for e in a.json()["environments"]}
    ids_b = {e["id"] for e in b.json()["environments"]}
    assert len(ids_a) == len(ids_b) == 3
    assert ids_a.isdisjoint(ids_b)


async def test_a_new_org_has_no_keys(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.get(f"{V1}/keys", headers=_auth(token))

    assert response.status_code == 200, response.text
    assert response.json()["keys"] == []


async def test_created_keys_are_listable(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    for env in ("development", "staging", "production"):
        await _mint(client, token, env)

    keys = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    assert len(keys) == 3
    assert {k["env"] for k in keys} == {"development", "staging", "production"}
    assert all(k["is_active"] for k in keys)


async def test_a_listed_key_never_carries_the_secret(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    for env in ("development", "staging", "production"):
        await _mint(client, token, env)

    keys = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    assert len(keys) == 3

    for key in keys:
        assert "api_key" not in key, "ApiKeyResponse must not be able to carry a secret"
        brand, env, discriminator = key["key_prefix"].split("_", 2)
        assert env in {"dev", "stg", "prod"}, "the environment is readable in the prefix"
        assert len(discriminator) == 4, "four characters of the secret, not the secret"


async def test_env_filter_narrows_the_list(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    await _mint(client, token, "development")
    await _mint(client, token, "production")

    response = await client.get(f"{V1}/keys?env=production", headers=_auth(token))

    keys = response.json()["keys"]
    assert len(keys) == 1
    assert keys[0]["env"] == "production"


async def test_a_member_cannot_read_the_key_list(client: AsyncClient, db_clean) -> None:
    owner = await _token(client)
    provisioned = await client.post(
        f"{V1}/members",
        json={"email": "member@example.com", "role": "member"},
        headers=_auth(owner),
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

    response = await client.get(f"{V1}/keys", headers=_auth(changed.json()["access_token"]))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_creating_a_key_returns_the_secret_once(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.post(
        f"{V1}/keys",
        json={"env": "production", "name": "ci-pipeline"},
        headers=_auth(token),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["api_key"].startswith(body["key_prefix"])
    assert len(body["api_key"]) > len(body["key_prefix"])
    assert body["environment"] == "production"

    listed = (await client.get(f"{V1}/keys?env=production", headers=_auth(token))).json()["keys"]
    assert len(listed) == 1, "the key exists because it was asked for, and only that one"


async def test_a_minted_key_carries_the_requested_scopes(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    created = await client.post(
        f"{V1}/keys",
        json={"env": "development", "name": "read-only", "scopes": ["query"]},
        headers=_auth(token),
    )
    key_id = created.json()["key_id"]

    keys = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    minted = next(k for k in keys if k["id"] == key_id)
    assert minted["scopes"] == ["query"]


async def test_an_unknown_scope_is_rejected_by_the_schema(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    response = await client.post(
        f"{V1}/keys",
        json={"env": "development", "scopes": ["quary"]},
        headers=_auth(token),
    )
    assert response.status_code == 422


async def test_renaming_changes_the_label_and_nothing_else(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    original = await _mint(client, token, "development", name="staging-probe", scopes=["query"])

    response = await client.patch(
        f"{V1}/keys/{original['key_id']}",
        json={"name": "dev-probe"},
        headers=_auth(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "dev-probe"
    assert body["id"] == original["key_id"]
    assert body["key_prefix"] == original["key_prefix"]
    assert body["scopes"] == ["query"]
    assert "api_key" not in body, "a rename must not be a way to re-read the secret"

    listed = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    assert [k["name"] for k in listed] == ["dev-probe"]


async def test_an_empty_name_is_rejected(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    key_id = (await _mint(client, token))["key_id"]

    response = await client.patch(f"{V1}/keys/{key_id}", json={"name": ""}, headers=_auth(token))
    assert response.status_code == 422


async def test_renaming_a_revoked_key_conflicts(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    key_id = (await _mint(client, token, "staging"))["key_id"]
    await client.delete(f"{V1}/keys/{key_id}", headers=_auth(token))

    response = await client.patch(
        f"{V1}/keys/{key_id}", json={"name": "whatever"}, headers=_auth(token)
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_revoked"


async def test_renaming_a_key_from_another_org_is_not_found(client: AsyncClient, db_clean) -> None:
    victim = await _signup(client)
    attacker = await _signup(client, email="attacker@example.com", org="Attacker Inc")

    key = await _mint(client, victim["tokens"]["access_token"], name="production-deploy")
    response = await client.patch(
        f"{V1}/keys/{key['key_id']}",
        json={"name": "owned"},
        headers=_auth(attacker["tokens"]["access_token"]),
    )

    assert response.status_code == 404

    still = (
        await client.get(f"{V1}/keys", headers=_auth(victim["tokens"]["access_token"]))
    ).json()["keys"]
    assert [k["name"] for k in still] == ["production-deploy"], "the name must not have moved"


async def test_revoking_hides_the_key_but_keeps_the_row(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    key_id = (
        await client.post(f"{V1}/keys", json={"env": "staging"}, headers=_auth(token))
    ).json()["key_id"]

    assert (await client.delete(f"{V1}/keys/{key_id}", headers=_auth(token))).status_code == 204

    live = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    assert key_id not in {k["id"] for k in live}

    with_revoked = (
        await client.get(f"{V1}/keys?include_revoked=true", headers=_auth(token))
    ).json()["keys"]
    revoked = next(k for k in with_revoked if k["id"] == key_id)
    assert revoked["is_active"] is False
    assert revoked["revoked_at"] is not None


async def test_re_revoking_conflicts_rather_than_succeeding_quietly(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    key_id = (
        await client.post(f"{V1}/keys", json={"env": "staging"}, headers=_auth(token))
    ).json()["key_id"]

    await client.delete(f"{V1}/keys/{key_id}", headers=_auth(token))
    again = await client.delete(f"{V1}/keys/{key_id}", headers=_auth(token))

    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_revoked"


async def test_a_key_from_another_org_is_not_found(client: AsyncClient, db_clean) -> None:
    victim = await _signup(client)
    attacker = await _signup(client, email="attacker@example.com", org="Attacker Inc")

    victim_key_id = (await _mint(client, victim["tokens"]["access_token"]))["key_id"]
    response = await client.delete(
        f"{V1}/keys/{victim_key_id}", headers=_auth(attacker["tokens"]["access_token"])
    )

    assert response.status_code == 404

    still_live = (
        await client.get(f"{V1}/keys", headers=_auth(victim["tokens"]["access_token"]))
    ).json()["keys"]
    assert victim_key_id in {k["id"] for k in still_live}, "the victim's key must survive"


async def test_rotation_mints_a_replacement_and_kills_the_original(
    client: AsyncClient, db_clean
) -> None:
    token = await _token(client)
    original = (
        await client.post(
            f"{V1}/keys",
            json={"env": "production", "name": "deploy", "scopes": ["index"]},
            headers=_auth(token),
        )
    ).json()

    rotated = await client.post(f"{V1}/keys/{original['key_id']}/rotate", headers=_auth(token))
    assert rotated.status_code == 200, rotated.text
    body = rotated.json()

    assert body["revoked_key_id"] == original["key_id"]
    assert body["key_id"] != original["key_id"]
    assert body["api_key"] != original["api_key"]

    keys = (await client.get(f"{V1}/keys?include_revoked=true", headers=_auth(token))).json()[
        "keys"
    ]
    by_id = {k["id"]: k for k in keys}
    assert by_id[original["key_id"]]["is_active"] is False
    assert by_id[body["key_id"]]["is_active"] is True


async def test_rotation_carries_name_and_scopes_across(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    original = (
        await client.post(
            f"{V1}/keys",
            json={"env": "development", "name": "narrow", "scopes": ["query"]},
            headers=_auth(token),
        )
    ).json()

    rotated = (
        await client.post(f"{V1}/keys/{original['key_id']}/rotate", headers=_auth(token))
    ).json()

    keys = (await client.get(f"{V1}/keys", headers=_auth(token))).json()["keys"]
    replacement = next(k for k in keys if k["id"] == rotated["key_id"])
    assert replacement["name"] == "narrow"
    assert replacement["scopes"] == ["query"]


async def test_rotating_a_revoked_key_conflicts(client: AsyncClient, db_clean) -> None:
    token = await _token(client)
    key_id = (
        await client.post(f"{V1}/keys", json={"env": "staging"}, headers=_auth(token))
    ).json()["key_id"]
    await client.delete(f"{V1}/keys/{key_id}", headers=_auth(token))

    response = await client.post(f"{V1}/keys/{key_id}/rotate", headers=_auth(token))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_revoked"

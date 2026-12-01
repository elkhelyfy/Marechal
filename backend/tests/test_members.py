from httpx import AsyncClient

V1 = "/v1"

OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "correct-horse-battery"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _signup(client: AsyncClient) -> dict:
    response = await client.post(
        f"{V1}/auth/signup",
        json={
            "email": OWNER_EMAIL,
            "password": OWNER_PASSWORD,
            "org_name": "Acme Consulting",
            "name": "Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _provision(client: AsyncClient, token: str, email: str, role: str = "member") -> dict:
    response = await client.post(
        f"{V1}/members", json={"email": email, "role": role}, headers=_auth(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _login(client: AsyncClient, email: str, password: str) -> dict:
    response = await client.post(f"{V1}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


async def test_provisioning_a_new_user_returns_a_one_time_password(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    body = await _provision(client, owner["tokens"]["access_token"], "member@example.com")

    assert body["default_password"], "a new account must come with a generated password"
    assert len(body["default_password"]) == 16
    assert body["user"]["must_change_password"] is True
    assert body["role"] == "member"


async def test_the_generated_password_actually_works(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    body = await _provision(client, owner["tokens"]["access_token"], "member@example.com")

    session = await _login(client, "member@example.com", body["default_password"])
    assert session["access_token"]


async def test_a_provisioned_user_is_gated_until_they_change_it(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    body = await _provision(client, owner["tokens"]["access_token"], "member@example.com")
    session = await _login(client, "member@example.com", body["default_password"])
    headers = _auth(session["access_token"])

    blocked = await client.get(f"{V1}/members", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "password_change_required"

    assert (await client.get(f"{V1}/auth/me", headers=headers)).status_code == 200


async def test_changing_the_provisioned_password_lifts_the_gate(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    body = await _provision(client, owner["tokens"]["access_token"], "member@example.com")
    session = await _login(client, "member@example.com", body["default_password"])

    changed = await client.post(
        f"{V1}/auth/change-password",
        json={
            "current_password": body["default_password"],
            "new_password": "a-password-they-chose",
        },
        headers=_auth(session["access_token"]),
    )
    assert changed.status_code == 200, changed.text

    allowed = await client.get(f"{V1}/members", headers=_auth(changed.json()["access_token"]))
    assert allowed.status_code == 200


async def test_provisioning_an_existing_user_adds_a_membership_without_a_password(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    token = owner["tokens"]["access_token"]

    first = await _provision(client, token, "shared@example.com")
    assert first["default_password"] is not None

    second_owner = await client.post(
        f"{V1}/auth/signup",
        json={
            "email": "other-owner@example.com",
            "password": "another-long-password",
            "org_name": "Beta LLC",
        },
    )
    assert second_owner.status_code == 201
    body = await _provision(
        client, second_owner.json()["tokens"]["access_token"], "shared@example.com"
    )
    assert body["default_password"] is None, "an existing account must keep its password"


async def test_provisioning_the_same_member_twice_conflicts(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    token = owner["tokens"]["access_token"]
    await _provision(client, token, "member@example.com")

    again = await client.post(
        f"{V1}/members", json={"email": "member@example.com"}, headers=_auth(token)
    )
    assert again.status_code == 409


async def test_members_are_listed_owners_first(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    token = owner["tokens"]["access_token"]
    await _provision(client, token, "member@example.com", role="member")
    await _provision(client, token, "admin@example.com", role="admin")

    body = (await client.get(f"{V1}/members", headers=_auth(token))).json()
    assert [m["role"] for m in body["members"]] == ["owner", "admin", "member"]


async def test_an_admin_cannot_grant_ownership(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    admin = await _provision(client, owner_token, "admin@example.com", role="admin")
    admin_session = await _login(client, "admin@example.com", admin["default_password"])
    admin_token = (
        await client.post(
            f"{V1}/auth/change-password",
            json={
                "current_password": admin["default_password"],
                "new_password": "admin-chosen-password",
            },
            headers=_auth(admin_session["access_token"]),
        )
    ).json()["access_token"]

    victim = await _provision(client, owner_token, "member@example.com", role="member")

    response = await client.patch(
        f"{V1}/members/{victim['user']['id']}/role",
        json={"role": "owner"},
        headers=_auth(admin_token),
    )
    assert response.status_code == 403


async def test_an_admin_cannot_touch_an_owner(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    admin = await _provision(client, owner_token, "admin@example.com", role="admin")
    admin_session = await _login(client, "admin@example.com", admin["default_password"])
    admin_token = (
        await client.post(
            f"{V1}/auth/change-password",
            json={
                "current_password": admin["default_password"],
                "new_password": "admin-chosen-password",
            },
            headers=_auth(admin_session["access_token"]),
        )
    ).json()["access_token"]

    demote = await client.patch(
        f"{V1}/members/{owner['user']['id']}/role",
        json={"role": "member"},
        headers=_auth(admin_token),
    )
    assert demote.status_code == 403

    remove = await client.delete(f"{V1}/members/{owner['user']['id']}", headers=_auth(admin_token))
    assert remove.status_code == 403


async def test_the_last_owner_cannot_be_demoted(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    second = await _provision(client, owner_token, "second@example.com", role="owner")

    ok = await client.patch(
        f"{V1}/members/{second['user']['id']}/role",
        json={"role": "admin"},
        headers=_auth(owner_token),
    )
    assert ok.status_code == 200, ok.text

    self_demote = await client.patch(
        f"{V1}/members/{owner['user']['id']}/role",
        json={"role": "admin"},
        headers=_auth(owner_token),
    )
    assert self_demote.status_code == 422
    assert self_demote.json()["error"]["code"] == "self_role_change"


async def test_demoting_the_last_owner_via_another_owner_conflicts(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    second = await _provision(client, owner_token, "second@example.com", role="owner")
    second_session = await _login(client, "second@example.com", second["default_password"])
    second_token = (
        await client.post(
            f"{V1}/auth/change-password",
            json={
                "current_password": second["default_password"],
                "new_password": "second-chosen-password",
            },
            headers=_auth(second_session["access_token"]),
        )
    ).json()["access_token"]

    first_demote = await client.patch(
        f"{V1}/members/{owner['user']['id']}/role",
        json={"role": "member"},
        headers=_auth(second_token),
    )
    assert first_demote.status_code == 200, first_demote.text

    retaliate = await client.patch(
        f"{V1}/members/{second['user']['id']}/role",
        json={"role": "member"},
        headers=_auth(owner_token),
    )
    assert retaliate.status_code == 403


async def test_nobody_can_remove_themselves(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    response = await client.delete(
        f"{V1}/members/{owner['user']['id']}",
        headers=_auth(owner["tokens"]["access_token"]),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "self_removal"


async def test_a_member_cannot_manage_anyone(client: AsyncClient, db_clean) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    member = await _provision(client, owner_token, "member@example.com", role="member")
    member_session = await _login(client, "member@example.com", member["default_password"])
    member_token = (
        await client.post(
            f"{V1}/auth/change-password",
            json={
                "current_password": member["default_password"],
                "new_password": "member-chosen-password",
            },
            headers=_auth(member_session["access_token"]),
        )
    ).json()["access_token"]

    invite = await client.post(
        f"{V1}/members", json={"email": "someone@example.com"}, headers=_auth(member_token)
    )
    assert invite.status_code == 403

    demote = await client.patch(
        f"{V1}/members/{owner['user']['id']}/role",
        json={"role": "member"},
        headers=_auth(member_token),
    )
    assert demote.status_code == 403

    assert (await client.get(f"{V1}/members", headers=_auth(member_token))).status_code == 200


async def test_removal_revokes_the_members_sessions_in_that_org(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    member = await _provision(client, owner_token, "member@example.com", role="member")
    member_session = await _login(client, "member@example.com", member["default_password"])

    removed = await client.delete(
        f"{V1}/members/{member['user']['id']}", headers=_auth(owner_token)
    )
    assert removed.status_code == 204

    refreshed = await client.post(
        f"{V1}/auth/refresh", json={"refresh_token": member_session["refresh_token"]}
    )
    assert refreshed.status_code == 401

    assert (
        await client.get(f"{V1}/auth/me", headers=_auth(member_session["access_token"]))
    ).status_code == 401


async def test_a_role_change_takes_effect_without_reissuing_a_token(
    client: AsyncClient, db_clean
) -> None:
    owner = await _signup(client)
    owner_token = owner["tokens"]["access_token"]

    member = await _provision(client, owner_token, "member@example.com", role="member")
    member_session = await _login(client, "member@example.com", member["default_password"])
    member_token = (
        await client.post(
            f"{V1}/auth/change-password",
            json={
                "current_password": member["default_password"],
                "new_password": "member-chosen-password",
            },
            headers=_auth(member_session["access_token"]),
        )
    ).json()["access_token"]

    assert (
        await client.post(
            f"{V1}/members", json={"email": "x@example.com"}, headers=_auth(member_token)
        )
    ).status_code == 403

    promoted = await client.patch(
        f"{V1}/members/{member['user']['id']}/role",
        json={"role": "admin"},
        headers=_auth(owner_token),
    )
    assert promoted.status_code == 200, promoted.text

    assert (
        await client.post(
            f"{V1}/members", json={"email": "x@example.com"}, headers=_auth(member_token)
        )
    ).status_code == 201

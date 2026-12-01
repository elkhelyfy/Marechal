from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from httpx import AsyncClient
from sqlalchemy import select

V1 = "/v1"

OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "correct-horse-battery"


async def _signup(
    client: AsyncClient,
    email: str = OWNER_EMAIL,
    password: str = OWNER_PASSWORD,
    org_name: str | None = "Acme Consulting",
) -> dict:
    payload: dict = {"email": email, "password": password, "name": "Owner"}
    if org_name is not None:
        payload["org_name"] = org_name
    response = await client.post(f"{V1}/auth/signup", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_signup_provisions_org_owner_and_three_environments(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client)

    assert body["org_name"] == "Acme Consulting"
    assert body["user"]["email"] == OWNER_EMAIL
    assert body["user"]["must_change_password"] is False

    token = body["tokens"]["access_token"]
    envs = (await client.get(f"{V1}/environments", headers=_auth(token))).json()["environments"]
    assert [e["kind"] for e in envs] == ["development", "staging", "production"]


async def test_signup_mints_no_api_keys(client: AsyncClient, db_clean) -> None:
    body = await _signup(client)
    assert "api_keys" not in body, "signup must hand out no credential at all"

    keys = (await client.get(f"{V1}/keys", headers=_auth(body["tokens"]["access_token"]))).json()[
        "keys"
    ]
    assert keys == [], "a fresh organization starts with no keys"


async def test_signup_names_the_org_after_the_email_when_unnamed(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client, org_name=None)
    assert body["org_name"] == OWNER_EMAIL


async def test_signup_stores_only_hashes(client: AsyncClient, db_clean, db_session) -> None:
    from app.db.model.api_key import ApiKey
    from app.db.model.user import User

    body = await _signup(client)
    token = body["tokens"]["access_token"]
    minted = await client.post(
        f"{V1}/keys",
        json={"env": "production", "name": "ci"},
        headers=_auth(token),
    )
    assert minted.status_code == 201, minted.text
    issued = {minted.json()["api_key"]}

    stored_hashes = set((await db_session.execute(select(ApiKey.key_hash))).scalars())
    assert stored_hashes.isdisjoint(issued), "a plaintext key reached the database"

    password_hash = await db_session.scalar(
        select(User.password_hash).where(User.email == OWNER_EMAIL)
    )
    assert password_hash is not None
    assert OWNER_PASSWORD not in password_hash
    assert password_hash.startswith("$argon2"), "expected argon2id, not a fast hash"


async def test_signup_rejects_a_duplicate_email(client: AsyncClient, db_clean) -> None:
    await _signup(client)
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD, "org_name": "Other"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


async def test_signup_enforces_the_password_floor(client: AsyncClient, db_clean) -> None:
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": "short@example.com", "password": "tooshort", "org_name": "X"},
    )
    assert response.status_code == 422


async def test_signup_rejects_whitespace_only_password(client: AsyncClient, db_clean) -> None:
    response = await client.post(
        f"{V1}/auth/signup",
        json={"email": "ws@example.com", "password": " " * 16, "org_name": "X"},
    )
    assert response.status_code == 422


async def test_login_returns_a_token_pair(client: AsyncClient, db_clean) -> None:
    await _signup(client)
    response = await client.post(
        f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"] and body["refresh_token"]


async def test_login_does_not_distinguish_unknown_email_from_wrong_password(
    client: AsyncClient, db_clean
) -> None:
    await _signup(client)

    wrong_password = await client.post(
        f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": "not-the-password"}
    )
    unknown_email = await client.post(
        f"{V1}/auth/login", json={"email": "nobody@example.com", "password": OWNER_PASSWORD}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


async def test_login_records_last_login_at(client: AsyncClient, db_clean) -> None:
    await _signup(client)
    before = (await client.get(f"{V1}/auth/me", headers=_auth(await _access(client)))).json()
    assert before["user"]["last_login_at"] is not None


async def _access(
    client: AsyncClient, email: str = OWNER_EMAIL, password: str = OWNER_PASSWORD
) -> str:
    response = await client.post(f"{V1}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


async def test_me_reports_the_owner_permission_set(client: AsyncClient, db_clean) -> None:
    from app.core.permissions import Permission

    await _signup(client)
    response = await client.get(f"{V1}/auth/me", headers=_auth(await _access(client)))
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["role"] == "owner"
    assert set(body["permissions"]) == {p.value for p in Permission}
    assert len(body["organizations"]) == 1


async def test_me_names_the_organization(client: AsyncClient, db_clean) -> None:
    await _signup(client)
    body = (await client.get(f"{V1}/auth/me", headers=_auth(await _access(client)))).json()
    assert body["org_name"] == "Acme Consulting"


async def test_unauthenticated_request_is_rejected_with_a_stable_code(
    client: AsyncClient, db_clean
) -> None:
    response = await client.get(f"{V1}/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_credentials"
    assert response.headers["www-authenticate"] == "Bearer"


async def test_a_garbage_token_is_rejected(client: AsyncClient, db_clean) -> None:
    response = await client.get(f"{V1}/auth/me", headers=_auth("not-a-jwt"))
    assert response.status_code == 401


async def test_a_token_signed_with_the_wrong_secret_is_rejected(
    client: AsyncClient, db_clean
) -> None:
    forged = jwt.encode(
        {
            "sub": str(uuid4()),
            "org": str(uuid4()),
            "typ": "access",
            "exp": datetime.now(UTC) + timedelta(minutes=15),
        },
        "not-the-real-secret",
        algorithm="HS256",
    )
    response = await client.get(f"{V1}/auth/me", headers=_auth(forged))
    assert response.status_code == 401


async def test_a_refresh_token_is_not_accepted_as_an_access_token(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client)
    response = await client.get(f"{V1}/auth/me", headers=_auth(body["tokens"]["refresh_token"]))
    assert response.status_code == 401


async def test_refresh_rotates_and_returns_a_new_pair(client: AsyncClient, db_clean) -> None:
    body = await _signup(client)
    original = body["tokens"]["refresh_token"]

    response = await client.post(f"{V1}/auth/refresh", json={"refresh_token": original})
    assert response.status_code == 200, response.text
    assert response.json()["refresh_token"] != original


async def test_reusing_a_rotated_refresh_token_revokes_every_session(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client)
    first = body["tokens"]["refresh_token"]

    rotated = (await client.post(f"{V1}/auth/refresh", json={"refresh_token": first})).json()[
        "refresh_token"
    ]

    replay = await client.post(f"{V1}/auth/refresh", json={"refresh_token": first})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "token_reuse_detected"

    after = await client.post(f"{V1}/auth/refresh", json={"refresh_token": rotated})
    assert after.status_code == 401


async def test_refresh_rejects_an_unknown_token(client: AsyncClient, db_clean) -> None:
    response = await client.post(f"{V1}/auth/refresh", json={"refresh_token": "nope"})
    assert response.status_code == 401


async def test_a_logged_out_token_does_not_trigger_family_revocation(
    client: AsyncClient, db_clean
) -> None:
    await _signup(client)
    old = (
        await client.post(
            f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
    ).json()

    await client.post(
        f"{V1}/auth/logout",
        json={"refresh_token": old["refresh_token"]},
        headers=_auth(old["access_token"]),
    )

    current = (
        await client.post(
            f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
    ).json()

    stale = await client.post(f"{V1}/auth/refresh", json={"refresh_token": old["refresh_token"]})
    assert stale.status_code == 401
    assert stale.json()["error"]["code"] != "token_reuse_detected"

    survived = await client.post(
        f"{V1}/auth/refresh", json={"refresh_token": current["refresh_token"]}
    )
    assert survived.status_code == 200, "a stale logged-out token killed a live session"


async def test_rotation_records_the_reason(client: AsyncClient, db_clean, db_session) -> None:
    from app.db.model.refresh_token import RefreshToken, RevokedReason

    body = await _signup(client)
    await client.post(f"{V1}/auth/refresh", json={"refresh_token": body["tokens"]["refresh_token"]})

    reasons = set(
        (
            await db_session.execute(
                select(RefreshToken.revoked_reason).where(RefreshToken.revoked_at.is_not(None))
            )
        ).scalars()
    )
    assert reasons == {RevokedReason.rotated.value}


async def test_logout_revokes_the_refresh_token(client: AsyncClient, db_clean) -> None:
    body = await _signup(client)
    tokens = body["tokens"]

    response = await client.post(
        f"{V1}/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers=_auth(tokens["access_token"]),
    )
    assert response.status_code == 204

    reused = await client.post(
        f"{V1}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reused.status_code == 401


async def test_logout_is_idempotent(client: AsyncClient, db_clean) -> None:
    body = await _signup(client)
    tokens = body["tokens"]
    headers = _auth(tokens["access_token"])

    first = await client.post(
        f"{V1}/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=headers
    )
    second = await client.post(
        f"{V1}/auth/logout", json={"refresh_token": "never-existed"}, headers=headers
    )
    assert first.status_code == second.status_code == 204


async def test_logout_all_sessions_kills_every_device(client: AsyncClient, db_clean) -> None:
    await _signup(client)
    session_a = (
        await client.post(
            f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
    ).json()
    session_b = (
        await client.post(
            f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
    ).json()

    response = await client.post(
        f"{V1}/auth/logout",
        json={"refresh_token": session_a["refresh_token"], "all_sessions": True},
        headers=_auth(session_a["access_token"]),
    )
    assert response.status_code == 204

    other = await client.post(
        f"{V1}/auth/refresh", json={"refresh_token": session_b["refresh_token"]}
    )
    assert other.status_code == 401


async def test_change_password_rotates_credentials_and_sessions(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client)
    tokens = body["tokens"]
    new_password = "an-entirely-different-one"

    response = await client.post(
        f"{V1}/auth/change-password",
        json={"current_password": OWNER_PASSWORD, "new_password": new_password},
        headers=_auth(tokens["access_token"]),
    )
    assert response.status_code == 200, response.text
    fresh = response.json()

    assert (
        await client.post(f"{V1}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 401
    assert (
        await client.post(f"{V1}/auth/refresh", json={"refresh_token": fresh["refresh_token"]})
    ).status_code == 200

    assert (
        await client.post(
            f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
        )
    ).status_code == 401
    assert (
        await client.post(f"{V1}/auth/login", json={"email": OWNER_EMAIL, "password": new_password})
    ).status_code == 200


async def test_change_password_requires_the_current_one(client: AsyncClient, db_clean) -> None:
    body = await _signup(client)
    response = await client.post(
        f"{V1}/auth/change-password",
        json={"current_password": "wrong", "new_password": "something-long-enough"},
        headers=_auth(body["tokens"]["access_token"]),
    )
    assert response.status_code == 401


async def test_change_password_rejects_reusing_the_same_password(
    client: AsyncClient, db_clean
) -> None:
    body = await _signup(client)
    response = await client.post(
        f"{V1}/auth/change-password",
        json={"current_password": OWNER_PASSWORD, "new_password": OWNER_PASSWORD},
        headers=_auth(body["tokens"]["access_token"]),
    )
    assert response.status_code == 409

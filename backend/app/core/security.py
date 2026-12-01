import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.exceptions import AuthenticationError

_hasher = PasswordHasher()

_DUMMY_HASH: Final[str] = _hasher.hash(secrets.token_urlsafe(32))

MIN_PASSWORD_LENGTH: Final[int] = 12


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    candidate = password_hash or _DUMMY_HASH
    try:
        _hasher.verify(candidate, password)
    except VerifyMismatchError, InvalidHashError:
        return False
    return password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def generate_password(length: int = 16) -> str:
    return secrets.token_urlsafe(length)[:length]


_KEY_DISCRIMINATOR_LEN: Final[int] = 4

ENV_ABBREVIATIONS: Final[dict[str, str]] = {
    "development": "dev",
    "staging": "stg",
    "production": "prod",
}


def mint_api_key(env_kind: str) -> tuple[str, str, str]:
    env = ENV_ABBREVIATIONS.get(env_kind, env_kind[:4])
    namespace = f"{settings.api_key_brand}_{env}_"
    secret = secrets.token_urlsafe(32)
    full_key = namespace + secret
    key_prefix = namespace + secret[:_KEY_DISCRIMINATOR_LEN]
    return full_key, key_prefix, hash_api_key(full_key)


def hash_api_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode()).hexdigest()


def api_key_prefix_of(full_key: str) -> str | None:
    parts = full_key.split("_", 2)
    if len(parts) != 3 or not parts[2]:
        return None
    brand, env, secret = parts
    return f"{brand}_{env}_{secret[:_KEY_DISCRIMINATOR_LEN]}"


def compare_digest(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)


def mint_refresh_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, hashlib.sha256(token.encode()).hexdigest()


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_TOKEN_TYPE: Final[str] = "access"


def issue_access_token(user_id: UUID, org_id: UUID) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "org": str(org_id),
        "typ": _TOKEN_TYPE,
        "iat": now,
        "exp": expires_at,
        "jti": str(uuid4()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_at


def decode_access_token(token: str) -> tuple[UUID, UUID]:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "org"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("access token has expired", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("invalid access token") from exc

    if payload.get("typ") != _TOKEN_TYPE:
        raise AuthenticationError("invalid access token")

    try:
        return UUID(payload["sub"]), UUID(payload["org"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("invalid access token") from exc

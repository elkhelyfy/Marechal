import os

_TEST_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://postgres:postgres@localhost:5432/marechal_test",
    "AUTH_STATIC_TOKEN": "test-token",
    "JWT_SECRET": "test-secret-not-used-outside-the-suite",
    "MODEL_EMBED": "test/embed",
    "MODEL_RERANK": "test/rerank",
    "MODEL_GENERATE": "test/generate",
    "MODEL_VISION": "test/vision",
}
for _key, _value in _TEST_ENV.items():
    os.environ.setdefault(_key, _value)

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import text

from app.clients import pg, redis
from app.main import app

_TRUNCATE_ROOTS = ("organizations", "users")


@pytest.fixture(autouse=True)
async def _dispose_pool_between_tests():
    yield
    await pg.dispose()
    try:
        await redis.close()
    except RedisError, OSError, RuntimeError:
        pass


@pytest.fixture
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_clean():
    async with pg.engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(_TRUNCATE_ROOTS)} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
async def db_session():
    async with pg.SessionLocal() as session:
        async with session.begin():
            yield session

import argparse
import asyncio
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from app.clients import meili, pg, qdrant, s3
from app.clients import redis as redis_client
from app.core.config import settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "postgres", "minio"}

KEEP_TABLES = {"alembic_version"}


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _targets() -> list[tuple[str, str]]:
    return [
        ("postgres", settings.database_url),
        ("qdrant", settings.qdrant_url),
        ("meilisearch", settings.meilisearch_url),
        ("storage", f"{settings.s3_endpoint_url} bucket={settings.s3_bucket}"),
        ("redis", settings.redis_url),
    ]


def _remote() -> list[str]:
    remote = []
    for name, url in (
        ("postgres", settings.database_url),
        ("qdrant", settings.qdrant_url),
        ("meilisearch", settings.meilisearch_url),
        ("storage", settings.s3_endpoint_url),
        ("redis", settings.redis_url),
    ):
        host = _host(url)
        if host and host not in LOCAL_HOSTS:
            remote.append(f"{name} -> {host}")
    return remote


async def _wipe_postgres() -> str:
    async with pg.engine.begin() as conn:
        rows = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        )
        tables = [t for (t,) in rows if t not in KEEP_TABLES]
        if not tables:
            return "no tables"
        joined = ", ".join(f'public."{t}"' for t in tables)
        await conn.execute(text(f"TRUNCATE {joined} RESTART IDENTITY CASCADE"))
    return f"{len(tables)} tables truncated"


async def _wipe_qdrant() -> str:
    existing = await qdrant.client.get_collections()
    names = [c.name for c in existing.collections]
    for name in names:
        await qdrant.client.delete_collection(name)
    return f"{len(names)} collections dropped"


async def _wipe_meili() -> str:
    if not settings.meili_enabled:
        return "disabled (MEILI_ENABLED=false)"
    indexes = await meili.client.get_indexes()
    uids = [index.uid for index in (indexes or [])]
    for uid in uids:
        await meili.client.delete_index_if_exists(uid)
    return f"{len(uids)} indexes dropped"


async def _wipe_storage() -> str:
    deleted = 0
    token: str | None = None
    while True:
        kwargs = {"Bucket": settings.s3_bucket, "MaxKeys": 1000}
        if token:
            kwargs["ContinuationToken"] = token
        listing = await s3._call(s3.client.list_objects_v2, **kwargs)
        keys = [{"Key": item["Key"]} for item in listing.get("Contents", [])]
        if keys:
            await s3._call(
                s3.client.delete_objects,
                Bucket=settings.s3_bucket,
                Delete={"Objects": keys, "Quiet": True},
            )
            deleted += len(keys)
        if not listing.get("IsTruncated"):
            break
        token = listing.get("NextContinuationToken")
    return f"{deleted} objects deleted"


async def _wipe_redis() -> str:
    await redis_client.client.flushdb()
    return "flushed (caches and the arq queue)"


STEPS = (
    ("postgres", _wipe_postgres),
    ("qdrant", _wipe_qdrant),
    ("meilisearch", _wipe_meili),
    ("storage", _wipe_storage),
    ("redis", _wipe_redis),
)


async def run() -> int:
    failures = 0
    for name, step in STEPS:
        try:
            result = await step()
        except Exception as exc:
            failures += 1
            print(f"  {name:14} FAILED  {type(exc).__name__}: {exc}")
        else:
            print(f"  {name:14} ok      {result}")

    await pg.dispose()
    await redis_client.close()
    await qdrant.close()
    await meili.close()
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Delete ALL data from Postgres, Qdrant, Meilisearch, object storage and "
            "Redis. The Postgres schema and the Alembic version survive; every row "
            "does not. There is no undo and no backup."
        ),
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Actually do it. Without this the script only prints what it would clear.",
    )
    parser.add_argument(
        "--force-remote",
        action="store_true",
        help=(
            "Required in addition to --yes when any store is not on localhost. "
            "Exists so a stray .env pointing at a shared environment cannot be "
            "wiped by a command someone ran out of habit."
        ),
    )
    args = parser.parse_args()

    print("Targets:")
    for name, url in _targets():
        print(f"  {name:14} {url}")

    remote = _remote()
    if remote:
        print("\nNOT LOCALHOST:")
        for line in remote:
            print(f"  {line}")

    if not args.yes:
        print("\nDry run. Nothing was deleted. Pass --yes to clear these stores.")
        return 0

    if remote and not args.force_remote:
        print("\nRefusing: some stores are not local. Pass --force-remote if you mean it.")
        return 2

    print("\nClearing:")
    failures = asyncio.run(run())
    if failures:
        print(f"\n{failures} store(s) failed. Re-run to retry — every step is idempotent.")
        return 1

    print("\nDone. Schema intact, data gone. Re-index anything you still need.")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    raise SystemExit(main())

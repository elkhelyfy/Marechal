import logging
from functools import partial
from typing import Any, BinaryIO
from urllib.parse import quote

import boto3
from anyio import to_thread
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.exceptions import NotFound

logger = logging.getLogger(__name__)

_MISSING_CODES = frozenset({"404", "NoSuchKey", "NoSuchBucket", "NotFound"})

_ALREADY_MINE = frozenset({"BucketAlreadyOwnedByYou", "BucketAlreadyExists"})


def _make_client(endpoint_url: str):
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=60,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


client = _make_client(settings.s3_endpoint_url)

_presign_client = (
    _make_client(settings.s3_public_endpoint_url) if settings.s3_public_endpoint_url else client
)


_TRANSFER = TransferConfig(
    multipart_threshold=8 * 1024 * 1024,
    multipart_chunksize=8 * 1024 * 1024,
    max_concurrency=4,
    use_threads=True,
)


def _error_code(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", ""))


async def _call(method: Any, /, **kwargs: Any) -> Any:
    return await to_thread.run_sync(partial(method, **kwargs))


async def ensure_bucket() -> None:
    try:
        await _call(client.head_bucket, Bucket=settings.s3_bucket)
        return
    except ClientError as exc:
        if _error_code(exc) not in _MISSING_CODES:
            raise

    kwargs: dict[str, Any] = {"Bucket": settings.s3_bucket}
    if settings.s3_region != "us-east-1":
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": settings.s3_region}

    try:
        await _call(client.create_bucket, **kwargs)
    except ClientError as exc:
        if _error_code(exc) not in _ALREADY_MINE:
            raise
    logger.info("s3_bucket_ready", extra={"bucket": settings.s3_bucket})


async def ping() -> None:
    await _call(client.head_bucket, Bucket=settings.s3_bucket)


async def put_stream(key: str, stream: BinaryIO, *, content_type: str) -> None:
    await _call(
        client.upload_fileobj,
        Fileobj=stream,
        Bucket=settings.s3_bucket,
        Key=key,
        ExtraArgs={"ContentType": content_type},
        Config=_TRANSFER,
    )


async def get_bytes(key: str) -> bytes:
    try:
        response = await _call(client.get_object, Bucket=settings.s3_bucket, Key=key)
    except ClientError as exc:
        if _error_code(exc) in _MISSING_CODES:
            raise NotFound(f"the stored file for this document is missing: {key}") from exc
        raise
    return await to_thread.run_sync(response["Body"].read)


async def delete(key: str) -> None:
    await _call(client.delete_object, Bucket=settings.s3_bucket, Key=key)


def presigned_get_url(
    key: str, *, filename: str, expires_in: int | None = None, inline: bool = False
) -> str:
    safe = "".join(c for c in filename if c.isprintable() and c not in '"\\').strip()
    ascii_fallback = safe.encode("ascii", "replace").decode("ascii") or "download"
    kind = "inline" if inline else "attachment"
    disposition = (
        f"{kind}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(safe or 'download')}"
    )

    return _presign_client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.s3_bucket,
            "Key": key,
            "ResponseContentDisposition": disposition,
        },
        ExpiresIn=expires_in or settings.s3_presign_ttl_seconds,
    )

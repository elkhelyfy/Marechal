from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any, Final

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core import metrics
from app.core.config import settings
from app.core.exceptions import UpstreamError

logger = logging.getLogger(__name__)

_RETRY_STATUSES: Final[frozenset[int]] = frozenset({408, 409, 425, 429, 500, 502, 503, 504})

PROVIDER_SEPARATOR: Final[str] = "@"


class TransientUpstreamError(Exception):
    pass


def _log_retry(state: RetryCallState) -> None:
    backend = state.args[0] if state.args else None
    name = getattr(backend, "name", "unknown")
    path = str(state.args[1]) if len(state.args) > 1 else "unknown"

    metrics.llm_retries_total.labels(provider=name, path=path).inc()
    logger.warning(
        "provider_retry",
        extra={
            "provider": name,
            "path": path,
            "attempt": state.attempt_number,
            "slept": state.idle_for,
        },
    )


class Provider:
    def __init__(
        self,
        name: str,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self.base_url = base_url
        self._api_key = api_key
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(timeout_seconds, connect=10.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                **(extra_headers or {}),
            },
        )

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def __repr__(self) -> str:
        return f"Provider(name={self.name!r}, base_url={self.base_url!r})"

    async def close(self) -> None:
        await self._client.aclose()

    async def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            raise UpstreamError(
                f"provider {self.name!r} has no API key set, so {path} cannot be called. "
                f"Set {self.name.upper()}_API_KEY, or point the role at another provider."
            )
        try:
            return await self._post(path, payload)
        except (TransientUpstreamError, httpx.TransportError) as exc:
            model = payload.get("model")
            target = f"{self.name}{path}" if model is None else f"{model!r} on {self.name}"
            raise UpstreamError(
                f"{target} is unavailable after retries ({type(exc).__name__}). "
                f"If this is a new provider or model, check the id is one this provider "
                f"actually serves."
            ) from exc

    @retry(
        retry=retry_if_exception_type((TransientUpstreamError, httpx.TransportError)),
        stop=stop_after_attempt(4),
        wait=wait_exponential_jitter(initial=1, max=15),
        before_sleep=_log_retry,
        reraise=True,
    )
    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        with metrics.observe(metrics.llm_duration, provider=self.name, path=path):
            try:
                response = await self._client.post(path, json=payload)
            except httpx.TransportError:
                self._count(path, "transport")
                raise
            except httpx.HTTPError as exc:
                self._count(path, "error")
                raise UpstreamError(
                    f"{self.name} could not be reached: {type(exc).__name__}"
                ) from exc

        return self._body(path, response)

    def _count(self, path: str, outcome: str) -> None:
        metrics.llm_requests_total.labels(provider=self.name, path=path, outcome=outcome).inc()

    def _body(self, path: str, response: httpx.Response) -> dict[str, Any]:
        if response.status_code in _RETRY_STATUSES:
            self._count(path, "transient")
            logger.warning(
                "provider_transient",
                extra={
                    "provider": self.name,
                    "status": response.status_code,
                    "path": path,
                    "body": response.text[:500],
                },
            )
            raise TransientUpstreamError(f"{response.status_code} from {self.name}{path}")

        if response.is_error:
            self._count(path, "error")
            logger.error(
                "provider_error",
                extra={
                    "provider": self.name,
                    "status": response.status_code,
                    "path": path,
                    "body": response.text[:500],
                },
            )
            raise UpstreamError(f"{self.name} rejected the request (HTTP {response.status_code})")

        try:
            body = response.json()
        except ValueError as exc:
            self._count(path, "error")
            raise UpstreamError(f"{self.name} returned a non-JSON response") from exc

        if not isinstance(body, dict):
            self._count(path, "error")
            raise UpstreamError(f"{self.name} returned an unexpected response shape")

        if body.get("error"):
            self._count(path, "error")
            logger.error(
                "provider_error_in_200",
                extra={"provider": self.name, "path": path, "body": str(body["error"])[:500]},
            )
            raise UpstreamError(f"{self.name} returned an error")

        self._count(path, "success")
        return body

    async def stream(self, path: str, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        if not self.configured:
            raise UpstreamError(
                f"provider {self.name!r} has no API key set, so {path} cannot be called. "
                f"Set {self.name.upper()}_API_KEY, or point the role at another provider."
            )

        timeout = httpx.Timeout(self._client.timeout.connect, read=None)

        try:
            async with self._client.stream(
                "POST", url=path, json=payload, timeout=timeout
            ) as response:
                if not response.is_success:
                    raw = (await response.aread()).decode("utf-8", errors="replace")
                    self._count(path, "error")
                    logger.error(
                        "provider_stream_error",
                        extra={
                            "provider": self.name,
                            "path": path,
                            "status": response.status_code,
                            "body": raw[:500],
                        },
                    )
                    model = payload.get("model")
                    target = f"{self.name}{path}" if model is None else f"{model!r} on {self.name}"
                    raise UpstreamError(
                        f"{target} refused a streaming request "
                        f"(HTTP {response.status_code}): {raw[:500]}"
                    )

                self._count(path, "success")

                pending: list[str] = []

                def _drain() -> list[dict[str, Any]]:
                    out: list[dict[str, Any]] = []
                    for item in pending:
                        try:
                            out.append(json.loads(item))
                        except ValueError as exc:
                            raise UpstreamError(
                                f"{self.name} returned a malformed streaming chunk"
                            ) from exc
                    pending.clear()
                    return out

                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line:
                        for chunk_body in _drain():
                            yield chunk_body
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[len("data:") :].strip()
                    if data == "[DONE]":
                        return
                    pending.append(data)

                for chunk_body in _drain():
                    yield chunk_body
        except httpx.TransportError as exc:
            self._count(path, "transport")
            raise UpstreamError(
                f"{self.name} stream broke mid-flight ({type(exc).__name__})"
            ) from exc


openrouter = Provider(
    "openrouter",
    base_url=settings.openrouter_base_url,
    api_key=settings.openrouter_api_key,
    timeout_seconds=settings.openrouter_timeout_seconds,
    extra_headers={
        "HTTP-Referer": settings.openrouter_referer,
        "X-Title": settings.openrouter_title,
    },
)

siliconflow = Provider(
    "siliconflow",
    base_url=settings.siliconflow_base_url,
    api_key=settings.siliconflow_api_key,
    timeout_seconds=settings.siliconflow_timeout_seconds,
)

_REGISTRY: Final[dict[str, Provider]] = {
    openrouter.name: openrouter,
    siliconflow.name: siliconflow,
}


cohere = Provider(
    "cohere",
    base_url=settings.cohere_base_url,
    api_key=settings.cohere_api_key,
    timeout_seconds=settings.cohere_timeout_seconds,
)

_UNREGISTERED: Final[tuple[Provider, ...]] = (cohere,)


def get(name: str) -> Provider:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise ValueError(
            f"unknown provider {name!r}; known providers are {', '.join(sorted(_REGISTRY))}"
        ) from None


def resolve(spec: str) -> tuple[Provider, str]:
    model, separator, name = spec.strip().rpartition(PROVIDER_SEPARATOR)
    if not separator:
        return get(settings.ai_provider), name.strip()
    return get(name.strip()), model.strip()


async def close_all() -> None:
    for backend in (*_REGISTRY.values(), *_UNREGISTERED):
        await backend.close()

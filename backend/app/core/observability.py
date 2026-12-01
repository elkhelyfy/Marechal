from __future__ import annotations

import logging

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.core import metrics
from app.core.config import settings

logger = logging.getLogger(__name__)

_EXCLUDED = ["/metrics", "/health", "/ready"]


def instrument(app: FastAPI) -> None:
    if not settings.metrics_enabled:
        logger.info("metrics_disabled")
        return

    metrics.record_build_info("api")

    (
        Instrumentator(
            excluded_handlers=_EXCLUDED,
            should_group_status_codes=False,
            should_instrument_requests_inprogress=True,
            inprogress_labels=True,
            registry=metrics.build_registry(),
        )
        .instrument(app)
        .expose(app, endpoint="/metrics", include_in_schema=False, tags=["internal"])
    )
    logger.info("metrics_enabled", extra={"multiprocess": metrics.MULTIPROCESS})


def serve_worker_metrics() -> None:
    if not settings.metrics_enabled or settings.metrics_worker_port == 0:
        return

    metrics.record_build_info("worker")

    from prometheus_client import start_http_server

    try:
        start_http_server(settings.metrics_worker_port, registry=metrics.build_registry())
    except OSError as exc:
        logger.warning(
            "worker_metrics_unavailable",
            extra={"port": settings.metrics_worker_port, "error": f"{type(exc).__name__}: {exc}"},
        )
        return

    logger.info("worker_metrics_serving", extra={"port": settings.metrics_worker_port})

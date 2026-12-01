import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.exceptions import AuthenticationError, DomainError

logger = logging.getLogger(__name__)

_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}


def _body(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    headers = _WWW_AUTHENTICATE if isinstance(exc, AuthenticationError) else None

    logger.info(
        "domain_error",
        extra={
            "code": exc.code,
            "status": exc.status_code,
            "path": request.url.path,
        },
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=_body(exc.code, exc.message),
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)

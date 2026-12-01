from __future__ import annotations

import logging
import os
import sys
import time
from typing import Final

from app.core.config import settings

_RESERVED: Final[frozenset[str]] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)

_LIBRARY_LEVELS: Final[dict[str, int]] = {
    "httpx": logging.WARNING,
    "httpcore": logging.WARNING,
    "urllib3": logging.WARNING,
    "boto3": logging.WARNING,
    "botocore": logging.WARNING,
    "s3transfer": logging.WARNING,
    "docling": logging.WARNING,
    "docling_core": logging.WARNING,
    "docling_ibm_models": logging.WARNING,
    "transformers": logging.WARNING,
    "huggingface_hub": logging.WARNING,
    "filelock": logging.WARNING,
    "asyncio": logging.WARNING,
    "multipart": logging.WARNING,
    "python_multipart": logging.WARNING,
    "arq": logging.INFO,
}

_JSON_FIELDS: Final[dict[str, str]] = {
    "asctime": "ts",
    "levelname": "level",
    "name": "logger",
    "message": "event",
}

_UVICORN_LOGGERS: Final[tuple[str, ...]] = ("uvicorn", "uvicorn.error", "uvicorn.access")

_LEVEL_COLOURS: Final[dict[str, str]] = {
    "DEBUG": "\033[38;5;244m",
    "INFO": "\033[38;5;39m",
    "WARNING": "\033[38;5;214m",
    "ERROR": "\033[38;5;196m",
    "CRITICAL": "\033[48;5;196;38;5;231m",
}
_RESET: Final[str] = "\033[0m"

_configured = False


def _extras(record: logging.LogRecord) -> list[tuple[str, object]]:
    return [
        (k, v) for k, v in record.__dict__.items() if k not in _RESERVED and not k.startswith("_")
    ]


class TextFormatter(logging.Formatter):
    def __init__(self, *, colour: bool) -> None:
        super().__init__(datefmt="%H:%M:%S")
        self._colour = colour

    def format(self, record: logging.LogRecord) -> str:
        level = record.levelname
        if self._colour and level in _LEVEL_COLOURS:
            level = f"{_LEVEL_COLOURS[level]}{level:<8}{_RESET}"
        else:
            level = f"{level:<8}"

        name = record.name if len(record.name) <= 26 else "~" + record.name[-25:]

        line = f"{self.formatTime(record, self.datefmt)} {level} {name:<26} {record.getMessage()}"

        fields = _extras(record)
        if fields:
            line += "  " + " ".join(f"{k}={_render(v)}" for k, v in fields)

        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            line += "\n" + self.formatStack(record.stack_info)
        return line


def _render(value: object) -> str:
    text = str(value)
    if not text or any(c in text for c in " \t\"'"):
        return '"' + text.replace('"', "'") + '"'
    return text


def _json_formatter() -> logging.Formatter:
    from pythonjsonlogger.json import JsonFormatter

    formatter = JsonFormatter(
        "{asctime}{levelname}{name}{message}",
        style="{",
        rename_fields=_JSON_FIELDS,
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    formatter.converter = time.gmtime
    return formatter


def _utf8(stream):
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except ValueError, OSError:
            pass
    return stream


def _want_colour(stream: object) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return bool(getattr(stream, "isatty", None) and stream.isatty())


def _use_json() -> bool:
    choice = settings.log_format.strip().casefold()
    if choice == "auto":
        return settings.app_env.strip().casefold() != "development"
    return choice == "json"


def configure() -> None:
    global _configured

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    stream = _utf8(sys.stderr)
    handler = logging.StreamHandler(stream)
    if _use_json():
        handler.setFormatter(_json_formatter())
    else:
        handler.setFormatter(TextFormatter(colour=_want_colour(stream)))

    root.addHandler(handler)
    root.setLevel(logging.DEBUG)

    app_level = logging.getLevelNamesMapping()[settings.log_level.strip().upper()]
    logging.getLogger("app").setLevel(app_level)
    logging.getLogger("scripts").setLevel(app_level)
    logging.getLogger("migrations").setLevel(app_level)

    for name, level in _LIBRARY_LEVELS.items():
        logging.getLogger(name).setLevel(level)

    _quiet_unnamed(app_level)

    _adopt_uvicorn()

    _configured = True
    logging.getLogger(__name__).info(
        "logging_configured",
        extra={
            "log_level": settings.log_level.strip().lower(),
            "format": "json" if _use_json() else "text",
            "access_log": settings.log_access,
        },
    )


def _quiet_unnamed(app_level: int) -> None:
    ours = ("app", "scripts", "migrations")
    for name in list(logging.root.manager.loggerDict):
        if name.startswith(ours) or name in _LIBRARY_LEVELS or name in _UVICORN_LOGGERS:
            continue
        logger = logging.getLogger(name)
        if logger.level == logging.NOTSET:
            logger.setLevel(max(logging.WARNING, app_level))


def _adopt_uvicorn() -> None:
    for name in _UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        logger.propagate = True

    access = logging.getLogger("uvicorn.access")
    access.setLevel(logging.INFO if settings.log_access else logging.WARNING)


def configured() -> bool:
    return _configured

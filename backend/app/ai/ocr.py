from __future__ import annotations

import base64
import hashlib
import logging
from typing import Final

from app.ai import provider
from app.clients import redis
from app.core.config import settings

logger = logging.getLogger(__name__)

_CHAT_PATH: Final[str] = "/chat/completions"

_MAX_TOKENS: Final[int] = 4096

_UNREADABLE: Final[str] = "[unreadable]"

_PROMPT: Final[str] = (
    "Transcribe all text in this page image, exactly as it appears. Preserve the "
    "reading order, headings, and paragraph breaks. Render tables as markdown, "
    "keeping every cell in its correct row and column. Transcribe numbers, dates, "
    "units and identifiers character by character.\n\n"
    "Rules you must follow:\n"
    f"- Do not infer, correct, complete or explain anything. Where text is illegible, "
    f"write {_UNREADABLE} and move on.\n"
    "- Do not describe the page, its layout, or its images. Only transcribe text.\n"
    "- Do not add a preamble, a summary, or any commentary of your own.\n"
    "- If the page contains no text at all, reply with exactly NO_TEXT."
)

_NO_TEXT: Final[str] = "NO_TEXT"


def _binding() -> tuple[provider.Provider, str]:
    return provider.resolve(settings.model_ocr)


def _cache_key(model: str, image: bytes) -> str:
    return f"ocr:{model}:{hashlib.sha256(image).hexdigest()}"


def _data_uri(image: bytes, media_type: str) -> str:
    return f"data:{media_type};base64,{base64.b64encode(image).decode('ascii')}"


def enabled() -> bool:
    return settings.model_ocr.strip().casefold() not in {"", "unused", "none", "disabled"}


async def transcribe(
    image: bytes,
    *,
    page_number: int,
    media_type: str = "image/png",
) -> str | None:
    if not image or not enabled():
        return None

    backend, model = _binding()
    key = _cache_key(model, image)

    cached = await redis.get_json(key)
    if isinstance(cached, str):
        return cached or None

    content = [
        {"type": "text", "text": _PROMPT},
        {"type": "image_url", "image_url": {"url": _data_uri(image, media_type)}},
    ]

    try:
        body = await backend.post(
            _CHAT_PATH,
            {
                "model": model,
                "max_tokens": _MAX_TOKENS,
                "temperature": 0,
                "messages": [{"role": "user", "content": content}],
            },
        )
    except Exception as exc:
        logger.warning(
            "ocr_unavailable",
            extra={
                "model": model,
                "page": page_number,
                "error": f"{type(exc).__name__}: {exc}",
            },
        )
        return None

    try:
        text = (body["choices"][0]["message"]["content"] or "").strip()
    except KeyError, IndexError, TypeError:
        logger.warning("ocr_malformed_response", extra={"model": model, "page": page_number})
        return None

    if not text or text.upper().startswith(_NO_TEXT):
        await redis.set_json(key, "", ttl_seconds=settings.vision_cache_ttl_seconds)
        logger.info("ocr_no_text", extra={"model": model, "page": page_number})
        return None

    await redis.set_json(key, text, ttl_seconds=settings.vision_cache_ttl_seconds)
    logger.info(
        "ocr_transcribed",
        extra={
            "model": model,
            "page": page_number,
            "characters": len(text),
            "unreadable_markers": text.count(_UNREADABLE),
        },
    )
    return text

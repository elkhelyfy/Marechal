import base64
import hashlib
import logging

from app.ai import provider
from app.clients import redis
from app.core.config import settings

logger = logging.getLogger(__name__)

_CHAT_PATH = "/chat/completions"

_MAX_TOKENS = 320

_PROMPT = (
    "Describe this image so it can be found by search. State what it is (chart, "
    "diagram, photo, screenshot, table image), its title or caption if visible, and "
    "the specific content: axis labels, series names, printed values, entity names, "
    "and any text appearing in the image. If it shows a trend or comparison, say what "
    "it is. Write plain factual sentences with no preamble. If the image carries no "
    "information — a logo, a rule, a decorative graphic — reply with exactly NO_CONTENT."
)

_NO_CONTENT = "NO_CONTENT"

_PROMPT_WHOLE_FILE = (
    "Describe this image so it can be found by search. State what it is (logo, icon, "
    "chart, diagram, photo, screenshot, table image), its title or caption if visible, "
    "and the specific content: axis labels, series names, printed values, entity names, "
    "and any text appearing in the image. If it shows a trend or comparison, say what "
    "it is. Write plain factual sentences with no preamble. This image is the entire "
    "document, so describe it even if it is only a logo, an icon, or a decorative "
    "graphic — name its subject, its visible text, and its colours."
)


def _binding() -> tuple[provider.Provider, str]:
    return provider.resolve(settings.model_vision)


def _cache_key(model: str, image: bytes, *, whole_file: bool) -> str:
    digest = hashlib.sha256(image).hexdigest()
    return f"vis:{model}:{digest}:whole" if whole_file else f"vis:{model}:{digest}"


def _data_uri(image: bytes, media_type: str) -> str:
    return f"data:{media_type};base64,{base64.b64encode(image).decode('ascii')}"


async def describe(
    image: bytes,
    *,
    media_type: str = "image/png",
    context: str | None = None,
    whole_file: bool = False,
) -> str | None:
    if not image:
        return None

    backend, model = _binding()
    key = _cache_key(model, image, whole_file=whole_file)

    cached = await redis.get_json(key)
    if isinstance(cached, str):
        return cached or None

    prompt = _PROMPT_WHOLE_FILE if whole_file else _PROMPT
    content: list[dict[str, object]] = [{"type": "text", "text": prompt}]
    if context:
        content.append(
            {"type": "text", "text": f"Surrounding context, for disambiguation: {context[:500]}"}
        )
    content.append({"type": "image_url", "image_url": {"url": _data_uri(image, media_type)}})

    try:
        body = await backend.post(
            _CHAT_PATH,
            {
                "model": model,
                "max_tokens": _MAX_TOKENS,
                "messages": [{"role": "user", "content": content}],
            },
        )
    except Exception as exc:
        logger.warning(
            "vision_unavailable",
            extra={"model": model, "error": f"{type(exc).__name__}: {exc}"},
        )
        return None

    try:
        text = (body["choices"][0]["message"]["content"] or "").strip()
    except KeyError, IndexError, TypeError:
        logger.warning("vision_malformed_response", extra={"model": model})
        return None

    if text.upper().startswith(_NO_CONTENT):
        if whole_file:
            logger.warning("vision_refused_whole_file", extra={"model": model})
            return None
        await redis.set_json(key, "", ttl_seconds=settings.vision_cache_ttl_seconds)
        return None

    if not text:
        logger.warning(
            "vision_empty_completion",
            extra={"model": model, "finish_reason": _finish_reason(body)},
        )
        return None

    await redis.set_json(key, text, ttl_seconds=settings.vision_cache_ttl_seconds)
    return text


def _finish_reason(body: dict) -> str | None:
    try:
        return body["choices"][0].get("finish_reason")
    except KeyError, IndexError, TypeError:
        return None


async def verify_model() -> None:
    if not settings.image_descriptions_enabled:
        return

    probe_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAR0lEQVR42mPU0NBgwAZOnDiBVdzCwoIk"
        "9UwMNAajFoxaQDlg/PDhA1XSOy71o3EwasFQyAej9cGoBaMWjNYHoxaMWsDAwAAAHXoYzcpT/YUAAAAA"
        "SUVORK5CYII="
    )
    backend, model = _binding()
    body = await backend.post(
        _CHAT_PATH,
        {
            "model": model,
            "max_tokens": 4,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Reply with the word ok."},
                        {
                            "type": "image_url",
                            "image_url": {"url": _data_uri(probe_png, "image/png")},
                        },
                    ],
                }
            ],
        },
    )
    if not body.get("choices"):
        raise RuntimeError(
            f"MODEL_VISION={model!r} accepted an image request but "
            "returned no choices — it may not be vision-capable"
        )
    logger.info("vision_model_verified", extra={"model": model, "provider": backend.name})

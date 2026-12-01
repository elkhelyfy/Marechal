import hashlib
import logging

from app.ai import provider
from app.clients import redis
from app.core.config import settings

logger = logging.getLogger(__name__)

_CHAT_PATH = "/chat/completions"

_MAX_TOKENS = 140

_MAX_CONTEXT_CHARS = 600

_SYSTEM_PROMPT = (
    "You write retrieval context for document excerpts.\n"
    "\n"
    "Given the beginning of a document and one excerpt from it, write one or two "
    "sentences (at most 60 words) that situate the excerpt within its document: the "
    "subject, the section it belongs to, and what question it answers. Write them so "
    "that someone searching for this excerpt's content would match your sentences.\n"
    "Reply with only those sentences. No preamble, no quotes, no lists."
)


def _binding() -> tuple[provider.Provider, str]:
    spec = settings.model_contextual or settings.model_generate
    return provider.resolve(spec)


def _cache_key(model: str, filename: str, chunk_text: str) -> str:
    digest = hashlib.sha256(f"{filename}\x00{chunk_text}".encode()).hexdigest()
    return f"ctx:{model}:{digest}"


def _user_prompt(*, filename: str, excerpt: str, heading_path: str | None, chunk_text: str) -> str:
    location = f'"{heading_path}"' if heading_path else "(unknown — no headings were detected)"
    return (
        f"Document filename: {filename}\n"
        f"\n"
        f"The document begins with:\n{excerpt}\n"
        f"\n"
        f"The excerpt appears under the heading path: {location}\n"
        f"\n"
        f"Excerpt:\n{chunk_text}"
    )


async def situate(
    *,
    filename: str,
    excerpt: str,
    heading_path: str | None,
    chunk_text: str,
) -> str | None:
    backend, model = _binding()

    key = _cache_key(model, filename, chunk_text)
    cached = await redis.get_json(key)
    if cached is not None:
        return cached if cached else None

    try:
        body = await backend.post(
            _CHAT_PATH,
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": _user_prompt(
                            filename=filename,
                            excerpt=excerpt,
                            heading_path=heading_path,
                            chunk_text=chunk_text,
                        ),
                    },
                ],
                "temperature": 0,
                "max_tokens": _MAX_TOKENS,
            },
        )
    except Exception as exc:
        logger.warning(
            "contextual_unavailable",
            extra={"model": model, "error": f"{type(exc).__name__}: {exc}"},
        )
        return None

    choices = body.get("choices")
    text = ""
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            text = (message.get("content") or "").strip()

    if not text:
        logger.warning("contextual_empty_response", extra={"model": model})
        return None

    text = text[:_MAX_CONTEXT_CHARS]
    await redis.set_json(key, text, ttl_seconds=settings.contextual_cache_ttl_seconds)
    return text

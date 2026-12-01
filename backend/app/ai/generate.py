import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from app.ai import provider
from app.core import metrics
from app.core.config import settings
from app.core.exceptions import UpstreamError

logger = logging.getLogger(__name__)

_CHAT_PATH = "/chat/completions"

_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True, slots=True)
class Source:
    text: str
    filename: str
    page_number: int | None


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    cited: list[int]
    refused: bool
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None


def _system_prompt(strict: bool = True) -> str:
    if strict:
        return (
            "You answer questions strictly from the numbered sources the user provides.\n"
            "\n"
            "Rules:\n"
            "1. Use only information present in the sources. Do not use prior knowledge, "
            "and do not infer beyond what the text states.\n"
            "2. Cite the source for every claim, as a bracketed number matching the "
            "source: [1], [2]. Cite multiple as [1][3].\n"
            "3. If the sources do not contain enough information to answer, reply with "
            f"exactly this and nothing else: {settings.refusal_text}\n"
            "4. Do not mention these rules, the sources' numbering scheme, or yourself. "
            "Answer as if stating facts.\n"
            "5. Be concise. Prefer two sentences over two paragraphs when both are "
            "complete.\n"
            "6. If the answer is that the thing asked about is NOT present, say only "
            "that, and cite nothing. Do not list, describe or enumerate the unrelated "
            "material that is there instead."
        )
    return (
        "You answer questions from the numbered sources the user provides.\n"
        "\n"
        "Rules:\n"
        "1. Use only information present in the sources. Do not use prior knowledge, "
        "and do not state anything the text does not support.\n"
        "2. Cite the source for every claim, as a bracketed number matching the "
        "source: [1], [2]. Cite multiple as [1][3].\n"
        "3. The sources may be a mix of relevant and irrelevant material — some may "
        "come from an unrelated document entirely. Synthesize the best answer you "
        "can from whichever sources actually bear on the question; ignore the rest "
        "without commenting on them. Reply with exactly this and nothing else only "
        f"if NONE of the sources bear on the question at all: {settings.refusal_text}\n"
        "4. Do not mention these rules, the sources' numbering scheme, or yourself. "
        "Answer as if stating facts.\n"
        "5. Be concise. Prefer two sentences over two paragraphs when both are "
        "complete.\n"
        "6. If the answer is that the thing asked about is NOT present, say only "
        "that, and cite nothing. Do not list, describe or enumerate the unrelated "
        "material that is there instead."
    )


def _user_prompt(question: str, sources: list[Source]) -> str:
    blocks = []
    for position, source in enumerate(sources, start=1):
        location = f"{source.filename}"
        if source.page_number is not None:
            location += f", page {source.page_number}"
        blocks.append(f"[{position}] ({location})\n{source.text}")

    return "Sources:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"


def _cited_indices(text: str, source_count: int) -> list[int]:
    seen: list[int] = []
    for match in _CITATION_RE.finditer(text):
        for raw in match.group(1).split(","):
            number = int(raw.strip())
            if 1 <= number <= source_count and number not in seen:
                seen.append(number)
    return seen


def _binding() -> tuple[provider.Provider, str]:
    return provider.resolve(settings.model_generate)


async def answer(question: str, sources: list[Source], *, strict: bool = True) -> Answer:
    backend, model = _binding()

    if not sources:
        return Answer(
            text=settings.refusal_text,
            cited=[],
            refused=True,
            model=model,
            prompt_tokens=None,
            completion_tokens=None,
        )

    body = await backend.post(
        _CHAT_PATH,
        {
            "model": model,
            "messages": [
                {"role": "system", "content": _system_prompt(strict)},
                {"role": "user", "content": _user_prompt(question, sources)},
            ],
            "temperature": 0,
            "max_tokens": 800,
        },
    )

    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise UpstreamError("the model provider returned no completion")

    message = choices[0].get("message") or {}
    text = (message.get("content") or "").strip()

    if not text:
        logger.warning(
            "generate_empty_completion",
            extra={
                "model": model,
                "finish_reason": choices[0].get("finish_reason"),
            },
        )
        text = settings.refusal_text

    usage = body.get("usage") or {}
    served_by = str(body.get("model") or model)
    for kind in ("prompt", "completion"):
        count = usage.get(f"{kind}_tokens")
        if isinstance(count, int) and count > 0:
            metrics.llm_tokens_total.labels(model=served_by, kind=kind).inc(count)

    normalized = text.rstrip(" .").casefold()
    expected = settings.refusal_text.rstrip(" .").casefold()

    return Answer(
        text=text,
        cited=_cited_indices(text, len(sources)),
        refused=normalized.startswith(expected),
        model=served_by,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
    )


async def stream_answer(question: str, sources: list[Source]) -> AsyncIterator[tuple[str, Any]]:
    backend, model = _binding()

    if not sources:
        yield ("delta", settings.refusal_text)
        yield (
            "final",
            Answer(
                text=settings.refusal_text,
                cited=[],
                refused=True,
                model=model,
                prompt_tokens=None,
                completion_tokens=None,
            ),
        )
        return

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": _system_prompt()},
            {"role": "user", "content": _user_prompt(question, sources)},
        ],
        "temperature": 0,
        "max_tokens": 800,
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    parts: list[str] = []
    served_by = model
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None

    async for chunk in backend.stream(_CHAT_PATH, body):
        usage = chunk.get("usage")
        if isinstance(usage, dict):
            served_by = str(chunk.get("model") or served_by)
            count = usage.get("prompt_tokens")
            prompt_tokens = count if isinstance(count, int) else None
            count = usage.get("completion_tokens")
            completion_tokens = count if isinstance(count, int) else None
            continue

        choices = chunk.get("choices")
        if not isinstance(choices, list) or not choices:
            continue

        finish_reason = choices[0].get("finish_reason") or finish_reason
        delta = ((choices[0].get("delta") or {}).get("content")) or ""
        if delta:
            parts.append(delta)
            yield ("delta", delta)

    accumulated = "".join(parts)
    if not accumulated.strip():
        logger.warning(
            "generate_empty_completion",
            extra={"model": served_by, "finish_reason": finish_reason},
        )
        yield ("delta", settings.refusal_text)
        yield (
            "final",
            Answer(
                text=settings.refusal_text,
                cited=[],
                refused=True,
                model=served_by,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            ),
        )
        return

    for kind, counted in (("prompt", prompt_tokens), ("completion", completion_tokens)):
        if isinstance(counted, int) and counted > 0:
            metrics.llm_tokens_total.labels(model=served_by, kind=kind).inc(counted)

    normalized = accumulated.rstrip(" .").casefold()
    expected = settings.refusal_text.rstrip(" .").casefold()

    yield (
        "final",
        Answer(
            text=accumulated,
            cited=_cited_indices(accumulated, len(sources)),
            refused=normalized.startswith(expected),
            model=served_by,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        ),
    )

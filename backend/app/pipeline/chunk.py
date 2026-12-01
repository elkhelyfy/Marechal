import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Protocol

from app.core.config import settings

if TYPE_CHECKING:
    from app.pipeline.parse import ParsedBlock

logger = logging.getLogger(__name__)

_PARAGRAPH_RE = re.compile(r"\n\s*\n+")

_SENTENCE_RE = re.compile(r"(?<=[.!?۔。！？])\s+")

_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")

_JOIN = "\n\n"


@dataclass(frozen=True, slots=True)
class TextChunk:
    chunk_index: int
    text: str
    page_number: int | None
    token_count: int
    chunk_type: str = "text"
    contextual_header: str | None = None
    bbox: dict[str, Any] | None = None
    figure_key: str | None = None

    def embedding_text(self) -> str:
        header = self.contextual_header
        if not header:
            return self.text

        head, _, deepest = header.rpartition(" > ")
        if deepest and self.text.lstrip().startswith(deepest):
            header = head
        return f"{header}\n\n{self.text}" if header else self.text


class _Encoder(Protocol):
    def encode(self, text: str) -> list[int]: ...
    def decode(self, tokens: list[int]) -> str: ...


_CHARS_PER_TOKEN = 4


@lru_cache(maxsize=1)
def _encoder() -> _Encoder | None:
    try:
        import tiktoken

        return tiktoken.get_encoding("cl100k_base")
    except Exception as exc:
        logger.warning(
            "tiktoken_unavailable_using_char_estimate",
            extra={"error": f"{type(exc).__name__}: {exc}"},
        )
        return None


def count_tokens(text: str) -> int:
    encoder = _encoder()
    if encoder is None:
        return max(1, len(text) // _CHARS_PER_TOKEN) if text else 0
    return len(encoder.encode(text))


def _tail(text: str, limit: int) -> str:
    if limit <= 0 or not text:
        return ""

    encoder = _encoder()
    if encoder is None:
        cut = max(0, len(text) - limit * _CHARS_PER_TOKEN)
        candidate = text[cut:]
    else:
        tokens = encoder.encode(text)
        if len(tokens) <= limit:
            return text
        candidate = encoder.decode(tokens[-limit:])

    _, separator, remainder = candidate.partition(" ")
    return (remainder if separator and remainder.strip() else candidate).strip()


def _hard_split(text: str, limit: int) -> list[str]:
    encoder = _encoder()
    if encoder is None:
        width = limit * _CHARS_PER_TOKEN
        return [text[i : i + width] for i in range(0, len(text), width)] or [text]

    tokens = encoder.encode(text)
    return [encoder.decode(tokens[i : i + limit]) for i in range(0, len(tokens), limit)] or [text]


def _split_to_fit(text: str, limit: int) -> list[str]:
    if count_tokens(text) <= limit:
        return [text]

    pieces: list[str] = []
    buffer = ""
    for sentence in _SENTENCE_RE.split(text):
        if not sentence.strip():
            continue
        candidate = f"{buffer} {sentence}".strip() if buffer else sentence
        if count_tokens(candidate) <= limit:
            buffer = candidate
            continue

        if buffer:
            pieces.append(buffer)
            buffer = ""
        if count_tokens(sentence) <= limit:
            buffer = sentence
        else:
            pieces.extend(_hard_split(sentence, limit))

    if buffer:
        pieces.append(buffer)
    return pieces or [text]


def chunk_text(
    text: str,
    *,
    page_number: int | None = None,
    chunk_tokens: int | None = None,
    overlap_tokens: int | None = None,
    start_index: int = 0,
    contextual_header: str | None = None,
) -> list[TextChunk]:
    budget = chunk_tokens if chunk_tokens is not None else settings.chunk_tokens
    overlap = overlap_tokens if overlap_tokens is not None else settings.chunk_overlap_tokens
    if overlap >= budget:
        raise ValueError(f"overlap_tokens ({overlap}) must be smaller than chunk_tokens ({budget})")

    join_cost = count_tokens(_JOIN)

    piece_limit = max(1, budget - overlap - join_cost)

    paragraphs = [p.strip() for p in _PARAGRAPH_RE.split(text) if p.strip()]
    pieces: list[str] = []
    for paragraph in paragraphs:
        if count_tokens(paragraph) <= budget:
            pieces.append(paragraph)
            continue
        pieces.extend(_split_to_fit(paragraph, piece_limit))

    chunks: list[TextChunk] = []
    buffer: list[str] = []
    buffer_tokens = 0

    def flush() -> str:
        body = _JOIN.join(buffer)
        chunks.append(
            TextChunk(
                chunk_index=start_index + len(chunks),
                text=body,
                page_number=page_number,
                token_count=count_tokens(body),
                contextual_header=contextual_header,
            )
        )
        return body

    for piece in pieces:
        piece_tokens = count_tokens(piece)

        cost = piece_tokens + (join_cost if buffer else 0)

        if buffer and buffer_tokens + cost > budget:
            body = flush()
            carry = _tail(body, overlap)
            buffer = [carry] if carry else []
            buffer_tokens = count_tokens(carry) if carry else 0
            cost = piece_tokens + (join_cost if buffer else 0)

            if buffer_tokens + cost > budget:
                buffer = []
                buffer_tokens = 0
                cost = piece_tokens

        buffer.append(piece)
        buffer_tokens += cost

    if buffer:
        flush()
    return chunks


def _table_chunks(block: ParsedBlock, *, start_index: int, budget: int) -> list[TextChunk]:
    text = block.text.strip()
    if count_tokens(text) <= budget:
        return [
            TextChunk(
                chunk_index=start_index,
                text=text,
                page_number=block.page_number,
                token_count=count_tokens(text),
                chunk_type="table",
                contextual_header=block.heading_path,
                bbox=block.bbox,
            )
        ]

    lines = [line for line in text.splitlines() if line.strip()]
    header_end = 0
    for index, line in enumerate(lines[:6]):
        if set(line.strip()) <= set("|-: "):
            header_end = index + 1
            break
    header = lines[:header_end] if header_end else lines[:1]
    body = lines[header_end:] if header_end else lines[1:]

    header_text = "\n".join(header)
    header_tokens = count_tokens(header_text)
    if header_tokens >= budget or not body:
        return [
            TextChunk(
                chunk_index=start_index,
                text=text,
                page_number=block.page_number,
                token_count=count_tokens(text),
                chunk_type="table",
                contextual_header=block.heading_path,
                bbox=block.bbox,
            )
        ]

    chunks: list[TextChunk] = []
    rows: list[str] = []
    running = header_tokens

    def emit() -> None:
        piece = "\n".join([*header, *rows])
        chunks.append(
            TextChunk(
                chunk_index=start_index + len(chunks),
                text=piece,
                page_number=block.page_number,
                token_count=count_tokens(piece),
                chunk_type="table",
                contextual_header=block.heading_path,
                bbox=block.bbox,
            )
        )

    for row in body:
        cost = count_tokens(row) + 1
        if rows and running + cost > budget:
            emit()
            rows = []
            running = header_tokens
        rows.append(row)
        running += cost
    if rows:
        emit()
    return chunks


def chunk_blocks(blocks: list[ParsedBlock]) -> list[TextChunk]:
    budget = settings.chunk_tokens
    chunks: list[TextChunk] = []

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue

        if block.kind == "table":
            chunks.extend(_table_chunks(block, start_index=len(chunks), budget=budget))
            continue

        if block.kind == "image":
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    text=text,
                    page_number=block.page_number,
                    token_count=count_tokens(text),
                    chunk_type="image_caption",
                    contextual_header=block.heading_path,
                    bbox=block.bbox,
                    figure_key=block.figure_key,
                )
            )
            continue

        normalized = _EXCESS_NEWLINES_RE.sub("\n\n", text.replace("\f", "\n\n"))
        chunks.extend(
            chunk_text(
                normalized,
                page_number=block.page_number,
                start_index=len(chunks),
                contextual_header=block.heading_path,
            )
        )
    return chunks

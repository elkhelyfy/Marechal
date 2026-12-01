from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from app.pipeline.chunk import TextChunk
from app.pipeline.provenance import PageRecord, Provenance

logger = logging.getLogger(__name__)

MAX_LOST_PAGE_RATIO: Final[float] = 0.25

MIN_CHARS_PER_PAGE: Final[float] = 20.0


class Verdict(StrEnum):
    ok = "ok"
    partial = "partial"
    failed = "failed"


@dataclass(frozen=True, slots=True)
class Assessment:
    verdict: Verdict
    reason: str
    chunks: int
    characters: int
    pages: int
    lost_pages: tuple[int, ...]

    @property
    def indexable(self) -> bool:
        return self.verdict is not Verdict.failed


def _lost_numbers(lost: tuple[PageRecord, ...]) -> tuple[int, ...]:
    return tuple(record.page_number for record in lost)


def assess(chunks: list[TextChunk], provenance: Provenance) -> Assessment:
    characters = sum(len(chunk.text) for chunk in chunks)
    lost = provenance.lost
    lost_numbers = _lost_numbers(lost)
    page_count = len(provenance.pages)

    def assessment(verdict: Verdict, reason: str) -> Assessment:
        return Assessment(
            verdict=verdict,
            reason=reason,
            chunks=len(chunks),
            characters=characters,
            pages=page_count,
            lost_pages=lost_numbers,
        )

    if not chunks:
        if lost:
            return assessment(
                Verdict.failed,
                f"no text could be read from any of the {len(lost)} page(s) in this "
                f"document — it is likely a scan the OCR rung could not transcribe",
            )
        return assessment(
            Verdict.failed,
            "the document produced no chunks — it appears to hold no text at all",
        )

    if page_count and characters / page_count < MIN_CHARS_PER_PAGE:
        return assessment(
            Verdict.failed,
            f"only {characters} characters across {page_count} pages "
            f"({characters / page_count:.0f} per page) — the extraction did not work, "
            f"even though it did not error",
        )

    if lost:
        ratio = len(lost) / page_count if page_count else 0.0
        if ratio > MAX_LOST_PAGE_RATIO:
            return assessment(
                Verdict.partial,
                f"{len(lost)} of {page_count} pages ({ratio:.0%}) could not be read: "
                f"pages {_format_pages(lost_numbers)}",
            )
        return assessment(
            Verdict.partial,
            f"{len(lost)} of {page_count} pages could not be read: "
            f"pages {_format_pages(lost_numbers)}",
        )

    return assessment(Verdict.ok, "all pages produced text")


def _format_pages(numbers: tuple[int, ...], *, limit: int = 12) -> str:
    if len(numbers) <= limit:
        return ", ".join(str(n) for n in numbers)
    shown = ", ".join(str(n) for n in numbers[:limit])
    return f"{shown} and {len(numbers) - limit} more"


def log(assessment: Assessment, *, filename: str, provenance: Provenance) -> None:
    payload = {
        "file": filename,
        "verdict": assessment.verdict.value,
        "reason": assessment.reason,
        "chunks": assessment.chunks,
        "characters": assessment.characters,
        "pages": assessment.pages,
        "provenance": provenance.summary(),
        "model_read_pages": list(provenance.read_by_model),
    }
    if assessment.verdict is Verdict.ok:
        logger.info("gate_passed", extra=payload)
    else:
        logger.warning("gate_flagged", extra=payload)

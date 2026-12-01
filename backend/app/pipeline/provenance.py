from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from app.pipeline.route import Action, Plan
from app.pipeline.signals import PageSignals


class Rung(StrEnum):
    parser = "parser"
    ocr = "ocr"
    dropped = "dropped"
    failed = "failed"


@dataclass(frozen=True, slots=True)
class PageRecord:
    page_number: int
    rung: Rung
    chars: int
    reason: str

    @property
    def has_content(self) -> bool:
        return self.rung in {Rung.parser, Rung.ocr} and self.chars > 0


@dataclass(frozen=True, slots=True)
class Provenance:
    pages: tuple[PageRecord, ...]

    @property
    def counts(self) -> dict[str, int]:
        return dict(Counter(page.rung.value for page in self.pages))

    @property
    def lost(self) -> tuple[PageRecord, ...]:
        return tuple(page for page in self.pages if not page.has_content)

    @property
    def read_by_model(self) -> tuple[int, ...]:
        return tuple(page.page_number for page in self.pages if page.rung is Rung.ocr)

    def summary(self) -> str:
        if not self.pages:
            return "no page-level provenance (the format has no pages)"
        parts = [f"{count} {rung}" for rung, count in sorted(self.counts.items())]
        return f"{len(self.pages)} pages: {', '.join(parts)}"


def assemble(
    plan: Plan,
    signals: list[PageSignals],
    ocr_records: tuple[PageRecord, ...],
) -> Provenance:
    chars = {signal.page_number: signal.chars for signal in signals}
    by_page: dict[int, PageRecord] = {}

    for page in plan.pages:
        if page.action is Action.keep:
            by_page[page.page_number] = PageRecord(
                page.page_number, Rung.parser, chars.get(page.page_number, 0), page.reason
            )
        elif page.action is Action.drop:
            by_page[page.page_number] = PageRecord(page.page_number, Rung.dropped, 0, page.reason)

    for record in ocr_records:
        by_page[record.page_number] = record

    return Provenance(pages=tuple(by_page[number] for number in sorted(by_page)))

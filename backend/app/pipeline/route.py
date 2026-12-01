from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.db.enums import ProcessingType
from app.pipeline.signals import PageSignals, Verdict


class Action(StrEnum):
    keep = "keep"
    ocr = "ocr"
    drop = "drop"


@dataclass(frozen=True, slots=True)
class PagePlan:
    page_number: int
    action: Action
    reason: str
    verdict: Verdict

    @property
    def costs_a_model_call(self) -> bool:
        return self.action is Action.ocr


@dataclass(frozen=True, slots=True)
class Plan:
    pages: tuple[PagePlan, ...]
    processing_type: ProcessingType
    ocr_budget: int

    @property
    def to_ocr(self) -> tuple[int, ...]:
        return tuple(p.page_number for p in self.pages if p.action is Action.ocr)

    @property
    def dropped(self) -> tuple[int, ...]:
        return tuple(p.page_number for p in self.pages if p.action is Action.drop)

    @property
    def unreadable(self) -> tuple[int, ...]:
        return tuple(p.page_number for p in self.pages if p.verdict is not Verdict.usable)


def plan(
    signals: list[PageSignals],
    *,
    processing_type: ProcessingType,
    ocr_budget: int,
) -> Plan:
    decisions: list[PagePlan] = []
    spent = 0

    for page in signals:
        if page.verdict is Verdict.usable:
            decisions.append(PagePlan(page.page_number, Action.keep, page.reason, page.verdict))
            continue

        if processing_type is ProcessingType.basic:
            decisions.append(
                PagePlan(
                    page.page_number,
                    Action.drop,
                    f"{page.reason}; processing_type=basic does not allow OCR",
                    page.verdict,
                )
            )
            continue

        if spent >= ocr_budget:
            decisions.append(
                PagePlan(
                    page.page_number,
                    Action.drop,
                    f"{page.reason}; OCR budget of {ocr_budget} pages is spent",
                    page.verdict,
                )
            )
            continue

        spent += 1
        decisions.append(PagePlan(page.page_number, Action.ocr, page.reason, page.verdict))

    return Plan(
        pages=tuple(decisions),
        processing_type=processing_type,
        ocr_budget=ocr_budget,
    )


def explain(plan_: Plan) -> str:
    notable = [p for p in plan_.pages if p.action is not Action.keep]
    if not notable:
        return f"all {len(plan_.pages)} pages had usable text"

    lines = [
        f"processing_type={plan_.processing_type.value}, "
        f"{len(plan_.pages)} pages, {len(notable)} needed attention:"
    ]
    lines.extend(f"  page {p.page_number}: {p.action.value} — {p.reason}" for p in notable)
    return "\n".join(lines)

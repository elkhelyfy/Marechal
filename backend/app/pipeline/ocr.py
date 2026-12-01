from __future__ import annotations

import logging
from dataclasses import dataclass
from io import BytesIO
from typing import Final

from anyio import to_thread

from app.ai import ocr as ocr_model
from app.core.config import settings
from app.pipeline import signals
from app.pipeline.parse import ParsedBlock
from app.pipeline.provenance import PageRecord, Rung
from app.pipeline.route import Plan

logger = logging.getLogger(__name__)

_MIN_OCR_SCALE: Final[float] = 2.0

_PDF: Final[str] = ".pdf"


@dataclass(frozen=True, slots=True)
class OcrOutcome:
    blocks: list[ParsedBlock]
    records: tuple[PageRecord, ...]


def applies_to(filename: str) -> bool:
    return filename.lower().endswith(_PDF)


def _render(data: bytes, page_numbers: tuple[int, ...], scale: float) -> dict[int, bytes]:
    import pypdfium2

    rendered: dict[int, bytes] = {}
    document = pypdfium2.PdfDocument(data)
    try:
        count = len(document)
        for number in page_numbers:
            index = number - 1
            if not 0 <= index < count:
                logger.warning("ocr_page_out_of_range", extra={"page": number, "pages": count})
                continue
            page = document[index]
            bitmap = page.render(scale=scale)
            try:
                image = bitmap.to_pil()
                buffer = BytesIO()
                image.save(buffer, format="PNG")
                rendered[number] = buffer.getvalue()
                image.close()
            finally:
                bitmap.close()
                page.close()
    finally:
        document.close()

    return rendered


async def run(plan: Plan, *, data: bytes, filename: str) -> OcrOutcome:
    records: list[PageRecord] = []
    blocks: list[ParsedBlock] = []

    targets = plan.to_ocr
    if not targets:
        return OcrOutcome(blocks=blocks, records=tuple(records))

    if not ocr_model.enabled():
        for number in targets:
            records.append(PageRecord(number, Rung.dropped, 0, "MODEL_OCR is not configured"))
        return OcrOutcome(blocks=blocks, records=tuple(records))

    if not applies_to(filename):
        for number in targets:
            records.append(
                PageRecord(
                    number,
                    Rung.dropped,
                    0,
                    "the OCR rung reads PDF page images only, and this is not a PDF",
                )
            )
        return OcrOutcome(blocks=blocks, records=tuple(records))

    scale = max(settings.image_scale, _MIN_OCR_SCALE)
    try:
        images = await to_thread.run_sync(_render, data, targets, scale)
    except Exception as exc:
        logger.warning(
            "ocr_render_failed",
            extra={"file": filename, "error": f"{type(exc).__name__}: {exc}"},
        )
        for number in targets:
            records.append(PageRecord(number, Rung.failed, 0, f"page could not be rendered: {exc}"))
        return OcrOutcome(blocks=blocks, records=tuple(records))

    for number in targets:
        image = images.get(number)
        if image is None:
            records.append(PageRecord(number, Rung.failed, 0, "page could not be rendered"))
            continue

        text = await ocr_model.transcribe(image, page_number=number)
        if not text:
            records.append(PageRecord(number, Rung.failed, 0, "the model returned no usable text"))
            continue

        judged = signals.evaluate(
            page_number=number, text=text, page_area=0.0, text_area=0.0, image_area=0.0
        )
        if judged.verdict is signals.Verdict.garbled:
            logger.warning(
                "ocr_rejected_garbled",
                extra={"page": number, "reason": judged.reason, "characters": len(text)},
            )
            records.append(
                PageRecord(number, Rung.failed, 0, f"transcription was garbled: {judged.reason}")
            )
            continue

        blocks.append(ParsedBlock(kind="text", text=text, page_number=number))
        records.append(PageRecord(number, Rung.ocr, len(text), "transcribed by the OCR rung"))

    logger.info(
        "ocr_rung_complete",
        extra={
            "file": filename,
            "escalated": len(targets),
            "transcribed": sum(1 for r in records if r.rung is Rung.ocr),
            "failed": sum(1 for r in records if r.rung is Rung.failed),
            "characters": sum(r.chars for r in records),
        },
    )
    return OcrOutcome(blocks=blocks, records=tuple(records))

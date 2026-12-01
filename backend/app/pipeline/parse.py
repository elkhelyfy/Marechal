import logging
import posixpath
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from io import BytesIO
from typing import Any, Final, Literal

from app.core.config import settings
from app.core.exceptions import UnsupportedMediaType, ValidationFailed

logger = logging.getLogger(__name__)

BlockKind = Literal["text", "table", "image"]

_PLAIN_TEXT: Final[frozenset[str]] = frozenset({".txt", ".md", ".csv"})

_DOCLING: Final[frozenset[str]] = frozenset({".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm"})

_IMAGE: Final[dict[str, str]] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

_TIFF: Final[frozenset[str]] = frozenset({".tif", ".tiff"})

_ENCODINGS: Final[tuple[str, ...]] = ("utf-8-sig", "utf-8", "cp1252", "latin-1")

_IMAGE_PLACEHOLDER_RE = re.compile(r"<!--\s*image\s*-->")

_EMPTY_MARKDOWN_RE = re.compile(r"^[\s#*_\-|]*$")

_FURNITURE: Final[frozenset[str]] = frozenset({"page_header", "page_footer"})

_HEADINGS: Final[frozenset[str]] = frozenset({"title", "section_header"})

_MAX_HEADING_DEPTH: Final[int] = 4


@dataclass(frozen=True, slots=True)
class ParsedBlock:
    kind: BlockKind
    text: str
    page_number: int | None = None
    heading_path: str | None = None
    bbox: dict[str, Any] | None = None
    image: bytes | None = None
    image_media_type: str = "image/png"
    figure_key: str | None = None
    whole_file: bool = False


@dataclass(frozen=True, slots=True)
class ParsedPage:
    number: int
    width: float
    height: float
    text: str
    text_area: float
    image_area: float

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass(frozen=True, slots=True)
class ParseResult:
    blocks: list[ParsedBlock]
    pages: tuple[ParsedPage, ...]

    @property
    def page_count(self) -> int:
        if self.pages:
            return len(self.pages)
        return len({b.page_number for b in self.blocks if b.page_number is not None})


def supported_extensions() -> frozenset[str]:
    return _PLAIN_TEXT | _DOCLING | frozenset(_IMAGE) | _TIFF


def _normalize_upload_image(data: bytes, extension: str, media_type: str) -> tuple[bytes, str]:
    if extension in _TIFF:
        from io import BytesIO

        from PIL import Image

        with Image.open(BytesIO(data)) as tiff:
            frames = getattr(tiff, "n_frames", 1)
            if frames > 1:
                logger.warning("image_multi_frame_first_frame", extra={"frames": frames})
            buffer = BytesIO()
            tiff.convert("RGB").save(buffer, format="PNG")
        return buffer.getvalue(), "image/png"
    if extension == ".jpg" or extension == ".jpeg":
        return data, media_type

    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as image:
            if image.mode in ("RGB", "L"):
                return data, media_type
            frames = getattr(image, "n_frames", 1)
            if frames > 1:
                logger.warning("image_multi_frame_first_frame", extra={"frames": frames})
            background = Image.new("RGB", image.size, (255, 255, 255))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.getchannel("A"))
            buffer = BytesIO()
            background.save(buffer, format="PNG")
            logger.info(
                "image_flattened_for_vision",
                extra={"mode": image.mode, "size": f"{image.size[0]}x{image.size[1]}"},
            )
            return buffer.getvalue(), "image/png"
    except UnsupportedMediaType:
        raise
    except Exception as exc:
        raise UnsupportedMediaType(
            f"this {media_type} could not be decoded ({type(exc).__name__}) — it may "
            "be corrupt or use a codec this parser does not ship",
        ) from exc


def _bbox_area(bbox: dict[str, Any] | None) -> float:
    if not bbox:
        return 0.0
    try:
        return abs(float(bbox["r"]) - float(bbox["l"])) * abs(float(bbox["t"]) - float(bbox["b"]))
    except KeyError, TypeError, ValueError:
        return 0.0


def _pages_from(
    blocks: list[ParsedBlock], geometry: dict[int, tuple[float, float]]
) -> tuple[ParsedPage, ...]:
    text: dict[int, list[str]] = {number: [] for number in geometry}
    text_area: dict[int, float] = dict.fromkeys(geometry, 0.0)
    image_area: dict[int, float] = dict.fromkeys(geometry, 0.0)

    for block in blocks:
        number = block.page_number
        if number is None or number not in geometry:
            continue
        area = _bbox_area(block.bbox)
        if block.kind == "image":
            image_area[number] += area
        else:
            text[number].append(block.text)
            text_area[number] += area

    return tuple(
        ParsedPage(
            number=number,
            width=width,
            height=height,
            text="\n".join(text[number]),
            text_area=text_area[number],
            image_area=image_area[number],
        )
        for number, (width, height) in sorted(geometry.items())
    )


def _decode(data: bytes) -> str:
    for encoding in _ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


@lru_cache(maxsize=1)
def _converter() -> Any:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.datamodel.settings import settings as docling_settings
    from docling.document_converter import DocumentConverter, PdfFormatOption

    docling_settings.perf.page_batch_size = settings.docling_page_batch_size

    pdf_options = PdfPipelineOptions()
    pdf_options.do_ocr = settings.ocr_enabled
    pdf_options.do_table_structure = True
    pdf_options.generate_page_images = False
    pdf_options.generate_picture_images = settings.image_descriptions_enabled
    pdf_options.images_scale = settings.image_scale
    pdf_options.do_picture_classification = False
    pdf_options.do_picture_description = False

    pdf_options.ocr_batch_size = settings.docling_page_batch_size
    pdf_options.layout_batch_size = settings.docling_page_batch_size
    pdf_options.table_batch_size = settings.docling_page_batch_size
    pdf_options.queue_max_size = settings.docling_queue_max_size

    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)}
    )


def warm() -> None:
    _converter()


def _clean(text: str) -> str:
    return _IMAGE_PLACEHOLDER_RE.sub("", text).strip()


def _provenance(item: Any) -> tuple[int | None, dict[str, Any] | None]:
    prov = getattr(item, "prov", None)
    if not prov:
        return None, None

    first = prov[0]
    page = getattr(first, "page_no", None)
    box = getattr(first, "bbox", None)
    if box is None:
        return page, None

    try:
        bbox = {
            "l": float(box.l),
            "t": float(box.t),
            "r": float(box.r),
            "b": float(box.b),
            "coord_origin": str(getattr(box, "coord_origin", "")),
        }
    except AttributeError, TypeError, ValueError:
        bbox = None
    return page, bbox


def _heading_path(stack: list[tuple[int, str]]) -> str | None:
    if not stack:
        return None
    return " > ".join(title for _, title in stack[-_MAX_HEADING_DEPTH:])


def _push_heading(stack: list[tuple[int, str]], level: int, title: str) -> None:
    while stack and stack[-1][0] >= level:
        stack.pop()
    stack.append((level, title))


def _geometry(document: Any) -> dict[int, tuple[float, float]]:
    pages = getattr(document, "pages", None) or {}
    geometry: dict[int, tuple[float, float]] = {}

    for number, page in pages.items():
        size = getattr(page, "size", None)
        try:
            width = float(getattr(size, "width", 0.0) or 0.0)
            height = float(getattr(size, "height", 0.0) or 0.0)
            index = int(number)
        except TypeError, ValueError:
            continue
        if width > 0 and height > 0:
            geometry[index] = (width, height)

    return geometry


def _report_page_failures(result: Any, filename: str) -> None:
    status = str(getattr(getattr(result, "status", None), "name", "") or "")
    if status not in {"PARTIAL_SUCCESS", "FAILURE"}:
        return

    errors = getattr(result, "errors", None) or []
    pages = sorted(
        {number for error in errors if isinstance(number := getattr(error, "page_no", None), int)}
    )
    logger.warning(
        "parser_pages_failed",
        extra={
            "file": filename,
            "status": status,
            "pages_named": pages,
            "errors": len(errors),
        },
    )


def _parse_with_docling(
    data: bytes, filename: str
) -> tuple[list[ParsedBlock], dict[int, tuple[float, float]]]:
    from docling.datamodel.base_models import DocumentStream
    from docling_core.types.doc import PictureItem, TableItem

    result = _converter().convert(
        DocumentStream(name=filename, stream=BytesIO(data)),
        raises_on_error=True,
    )
    _report_page_failures(result, filename)
    document = result.document

    blocks: list[ParsedBlock] = []
    stack: list[tuple[int, str]] = []
    buffer: list[str] = []
    buffer_page: int | None = None
    buffer_path: str | None = None

    def flush() -> None:
        nonlocal buffer, buffer_page, buffer_path
        if buffer:
            body = _clean("\n\n".join(buffer))
            if body and not _EMPTY_MARKDOWN_RE.match(body):
                blocks.append(
                    ParsedBlock(
                        kind="text",
                        text=body,
                        page_number=buffer_page,
                        heading_path=buffer_path,
                    )
                )
        buffer = []
        buffer_page = None
        buffer_path = None

    for item, level in document.iterate_items():
        label = str(getattr(getattr(item, "label", None), "value", "") or "")
        page, bbox = _provenance(item)

        if isinstance(item, TableItem):
            flush()
            try:
                markdown = item.export_to_markdown(document).strip()
            except Exception as exc:
                logger.warning(
                    "table_export_failed",
                    extra={"file": filename, "error": f"{type(exc).__name__}: {exc}"},
                )
                continue
            if not markdown or _EMPTY_MARKDOWN_RE.match(markdown):
                continue
            caption = ""
            try:
                caption = (item.caption_text(document) or "").strip()
            except Exception:
                caption = ""
            body = f"{caption}\n\n{markdown}" if caption else markdown
            blocks.append(
                ParsedBlock(
                    kind="table",
                    text=body,
                    page_number=page,
                    heading_path=_heading_path(stack),
                    bbox=bbox,
                )
            )
            continue

        if isinstance(item, PictureItem):
            flush()
            if not settings.image_descriptions_enabled:
                continue
            image = _picture_png(item, document)
            if image is None:
                continue
            caption = ""
            try:
                caption = (item.caption_text(document) or "").strip()
            except Exception:
                caption = ""
            blocks.append(
                ParsedBlock(
                    kind="image",
                    text="",
                    page_number=page,
                    heading_path=_join_context(_heading_path(stack), caption),
                    bbox=bbox,
                    image=image,
                )
            )
            continue

        text = _clean(str(getattr(item, "text", "") or ""))
        if not text or label in _FURNITURE:
            continue

        if label in _HEADINGS:
            flush()
            _push_heading(stack, level, text)
            buffer = [text]
            buffer_page = page
            buffer_path = _heading_path(stack)
            continue

        path = _heading_path(stack)
        if buffer and (page != buffer_page or path != buffer_path):
            flush()
        if not buffer:
            buffer_page = page
            buffer_path = path
        buffer.append(text)

    flush()
    return blocks, _geometry(document)


def _picture_png(item: Any, document: Any) -> bytes | None:
    try:
        image = item.get_image(document)
    except Exception as exc:
        logger.warning("picture_extract_failed", extra={"error": f"{type(exc).__name__}: {exc}"})
        return None

    if image is None:
        return None
    if image.width * image.height < settings.vision_min_image_pixels:
        return None

    try:
        buffer = BytesIO()
        image.save(buffer, format="PNG")
    except Exception as exc:
        logger.warning("picture_encode_failed", extra={"error": f"{type(exc).__name__}: {exc}"})
        return None
    return buffer.getvalue()


def _join_context(heading_path: str | None, caption: str) -> str | None:
    if heading_path and caption:
        return f"{heading_path} > {caption}"
    return caption or heading_path or None


async def describe_images(blocks: list[ParsedBlock]) -> list[ParsedBlock]:
    if not settings.image_descriptions_enabled:
        return [b for b in blocks if b.kind != "image"]

    from app.ai import vision

    cap = settings.vision_max_images_per_document
    pending = [i for i, b in enumerate(blocks) if b.kind == "image"]
    if len(pending) > cap:
        logger.warning(
            "vision_image_cap_reached",
            extra={"images": len(pending), "cap": cap, "skipped": len(pending) - cap},
        )
        pending = pending[:cap]

    described: dict[int, str] = {}
    for index in pending:
        block = blocks[index]
        if block.image is None:
            continue
        text = await vision.describe(
            block.image,
            media_type=block.image_media_type,
            context=block.heading_path,
            whole_file=block.whole_file,
        )
        if text:
            described[index] = text

    out: list[ParsedBlock] = []
    for index, block in enumerate(blocks):
        if block.kind != "image":
            out.append(block)
            continue
        text = described.get(index)
        if not text:
            continue
        out.append(replace(block, text=text))

    if pending:
        logger.info(
            "images_described",
            extra={
                "found": sum(1 for b in blocks if b.kind == "image"),
                "described": len(described),
                "model": settings.model_vision,
            },
        )
    return out


def parse(data: bytes, filename: str) -> ParseResult:
    extension = posixpath.splitext(filename)[1].lower()
    geometry: dict[int, tuple[float, float]] = {}

    if extension in _PLAIN_TEXT:
        text = _decode(data).strip()
        blocks = [ParsedBlock(kind="text", text=text)] if text else []
    elif extension in _IMAGE or extension in _TIFF:
        data, media_type = _normalize_upload_image(
            data, extension, _IMAGE.get(extension, "image/png")
        )
        blocks = [
            ParsedBlock(
                kind="image",
                text="",
                image=data,
                image_media_type=media_type,
                heading_path=posixpath.splitext(posixpath.basename(filename))[0] or None,
                whole_file=True,
            )
        ]
    elif extension in _DOCLING:
        blocks, geometry = _parse_with_docling(data, filename)
    else:
        raise UnsupportedMediaType(
            f"'{extension or filename}' has no parser; supported: "
            f"{', '.join(sorted(supported_extensions()))}"
        )

    pages = _pages_from(blocks, geometry)

    if not blocks and not pages:
        raise ValidationFailed(
            "nothing could be extracted from this file — it may be empty, encrypted, "
            "or a format the parser cannot read",
            code="no_text_extracted",
        )

    counts = {kind: sum(1 for b in blocks if b.kind == kind) for kind in ("text", "table", "image")}
    logger.info(
        "parsed",
        extra={
            "file": filename,
            "parser": (
                "plain"
                if extension in _PLAIN_TEXT
                else "image"
                if extension in _IMAGE or extension in _TIFF
                else "docling"
            ),
            "pages": len(pages)
            or len({b.page_number for b in blocks if b.page_number is not None}),
            "blocks": len(blocks),
            "text_blocks": counts["text"],
            "tables": counts["table"],
            "images": counts["image"],
            "characters": sum(len(b.text) for b in blocks),
        },
    )
    return ParseResult(blocks=blocks, pages=pages)

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

MIN_CHARS: Final[int] = 80

MIN_TEXT_COVERAGE: Final[float] = 0.05

SUBSTANTIAL_CHARS: Final[int] = 300


MAX_REPLACEMENT_RATIO: Final[float] = 0.01
MAX_CONTROL_RATIO: Final[float] = 0.02
MIN_LETTER_RATIO: Final[float] = 0.55
MIN_VOWEL_WORD_RATIO: Final[float] = 0.55
MIN_MEAN_WORD_LENGTH: Final[float] = 1.5
MAX_MEAN_WORD_LENGTH: Final[float] = 15.0

MIN_CHARS_FOR_GARBLE_CHECK: Final[int] = 200

_REPLACEMENT: Final[str] = "�"
_LATIN_VOWELS: Final[frozenset[str]] = frozenset("aeiouyàáâãäåèéêëìíîïòóôõöùúûüýÿ")

_ARABIC_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)


class Verdict(StrEnum):
    usable = "usable"
    empty = "empty"
    garbled = "garbled"


@dataclass(frozen=True, slots=True)
class PageSignals:
    page_number: int
    chars: int
    text_coverage: float
    image_coverage: float
    letter_ratio: float
    vowel_word_ratio: float
    verdict: Verdict
    reason: str

    @property
    def needs_a_model_to_read(self) -> bool:
        return self.verdict is not Verdict.usable


def _is_arabic(char: str) -> bool:
    codepoint = ord(char)
    return any(low <= codepoint <= high for low, high in _ARABIC_RANGES)


def _ratios(text: str) -> tuple[float, float, float, float, float]:
    if not text:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    total = len(text)
    replacement = text.count(_REPLACEMENT) / total

    control = sum(1 for c in text if unicodedata.category(c) == "Cc" and c not in "\t\n\r") / total

    non_space = [c for c in text if not c.isspace()]
    letter_ratio = (sum(1 for c in non_space if c.isalpha()) / len(non_space)) if non_space else 0.0

    words = [w for w in text.split() if any(c.isalpha() for c in w)]
    if not words:
        return replacement, control, letter_ratio, 0.0, 0.0

    mean_word_length = sum(len(w) for w in words) / len(words)

    latin_words = [w for w in words if not any(_is_arabic(c) for c in w)]
    if not latin_words:
        vowel_word_ratio = 1.0
    else:
        with_vowel = sum(1 for w in latin_words if any(c in _LATIN_VOWELS for c in w.lower()))
        vowel_word_ratio = with_vowel / len(latin_words)

    return replacement, control, letter_ratio, vowel_word_ratio, mean_word_length


def _garble_reason(
    chars: int,
    replacement: float,
    control: float,
    letter_ratio: float,
    vowel_word_ratio: float,
    mean_word_length: float,
) -> str | None:
    if chars < MIN_CHARS_FOR_GARBLE_CHECK:
        return None
    if replacement > MAX_REPLACEMENT_RATIO:
        return f"{replacement:.0%} of characters are U+FFFD — the bytes failed to decode"
    if control > MAX_CONTROL_RATIO:
        return f"{control:.0%} of characters are control codes"
    if letter_ratio < MIN_LETTER_RATIO:
        return (
            f"only {letter_ratio:.0%} of non-space characters are letters — "
            "typical of a broken CID font encoding"
        )
    if vowel_word_ratio < MIN_VOWEL_WORD_RATIO:
        return f"only {vowel_word_ratio:.0%} of Latin-script words contain a vowel"
    if not MIN_MEAN_WORD_LENGTH <= mean_word_length <= MAX_MEAN_WORD_LENGTH:
        return f"mean word length is {mean_word_length:.1f} characters"
    return None


def evaluate(
    *,
    page_number: int,
    text: str,
    page_area: float,
    text_area: float,
    image_area: float,
) -> PageSignals:
    chars = len(text.strip())
    replacement, control, letter_ratio, vowel_word_ratio, mean_word_length = _ratios(text)

    text_coverage = (text_area / page_area) if page_area > 0 else 0.0
    image_coverage = (image_area / page_area) if page_area > 0 else 0.0

    def signals(verdict: Verdict, reason: str) -> PageSignals:
        return PageSignals(
            page_number=page_number,
            chars=chars,
            text_coverage=text_coverage,
            image_coverage=image_coverage,
            letter_ratio=letter_ratio,
            vowel_word_ratio=vowel_word_ratio,
            verdict=verdict,
            reason=reason,
        )

    if chars < MIN_CHARS:
        return signals(Verdict.empty, f"only {chars} characters extracted")

    garbled = _garble_reason(
        chars, replacement, control, letter_ratio, vowel_word_ratio, mean_word_length
    )
    if garbled:
        return signals(Verdict.garbled, garbled)

    if page_area > 0 and chars < SUBSTANTIAL_CHARS and text_coverage < MIN_TEXT_COVERAGE:
        return signals(
            Verdict.empty,
            f"text covers {text_coverage:.1%} of the page — the content is an image",
        )

    return signals(Verdict.usable, "text layer is present and reads as language")

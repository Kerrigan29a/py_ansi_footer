# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Measure, clip and format trusted text in terminal cells."""

import re
from dataclasses import dataclass, replace
from typing import Literal, TypeVar

import wcwidth

from ansi_footer.ansi import RESET_FORMAT

_SegmentT = TypeVar("_SegmentT", bound="Segment")
_CONTROL_CODES: Literal["parse"] = "parse"
_TAB_SIZE = 8
_AMBIGUOUS_WIDTH = 1
_TERM_PROGRAM = False
_ANSI_INTRODUCERS = frozenset(("\033", "\x90", "\x98", "\x9b", "\x9d", "\x9e", "\x9f"))
_SGR_PATTERN = r"(?:\033\[|\x9b)[0-9:;]*m"
_SGR = re.compile(_SGR_PATTERN)
_SGR_WRAPPER = re.compile(f"(?:{_SGR_PATTERN})*")
_FULL_SGR_RESET = re.compile(r"(?:\033\[|\x9b)(?:0)?m")


def _require_sgr_wrapper(value: str, *, name: str) -> None:
    if _SGR_WRAPPER.fullmatch(value) is None:
        raise ValueError(f"{name} must contain only complete SGR sequences")


@dataclass(frozen=True)
class Segment:
    """Keep trusted single-line text separate from SGR formatting.

    `text` must be free of ANSI introducers. `prefix` and `suffix` accept
    complete Select Graphic Rendition sequences, such as a foreground
    color or a reset. Invalid wrappers raise `ValueError`. Keep tabs,
    newlines and other control characters out of the text.
    """

    text: str
    prefix: str = ""
    suffix: str = ""

    def __post_init__(self) -> None:
        if any(character in _ANSI_INTRODUCERS for character in self.text):
            raise ValueError("Segment.text must not contain ANSI control introducers")
        _require_sgr_wrapper(self.prefix, name="Segment.prefix")
        _require_sgr_wrapper(self.suffix, name="Segment.suffix")

    def render(self) -> str:
        """Return formatted text, adding a full reset if formatting is active."""
        return self.repeat(1)

    def repeat(self, count: int) -> str:
        """Repeat the text inside one pair of wrappers, or return an empty string."""
        if count <= 0:
            return ""
        text = self.text * count
        if not self.prefix and not self.suffix:
            return text
        return contain_sgr(f"{self.prefix}{text}{self.suffix}")

    def with_format(self: _SegmentT, prefix: str = "", suffix: str = "") -> _SegmentT:
        """Copy the text with new wrappers. Omit both to clear formatting."""
        return replace(self, prefix=prefix, suffix=suffix)


def content_segment(content: object, /) -> Segment:
    """Keep an existing segment or convert a value to plain text."""
    if isinstance(content, Segment):
        return content
    return Segment(str(content))


def cell_width(text: str) -> int:
    """Measure terminal cells, counting ambiguous characters as one cell."""
    return wcwidth.width(
        text,
        control_codes=_CONTROL_CODES,
        tabsize=_TAB_SIZE,
        ambiguous_width=_AMBIGUOUS_WIDTH,
        term_program=_TERM_PROGRAM,
    )


def contain_sgr(text: str) -> str:
    """End any SGR run with a full reset to protect the next segment."""
    sgr_sequences = _SGR.findall(text)
    if sgr_sequences and not _FULL_SGR_RESET.fullmatch(sgr_sequences[-1]):
        return f"{text}{RESET_FORMAT}"
    return text


def clip_text(text: str, columns: int) -> str:
    """Clip to whole graphemes and close any SGR run left open at the cut."""
    if columns <= 0:
        return ""
    clipped = wcwidth.clip(
        text,
        0,
        columns,
        tabsize=_TAB_SIZE,
        ambiguous_width=_AMBIGUOUS_WIDTH,
        propagate_sgr=False,
        control_codes=_CONTROL_CODES,
        term_program=_TERM_PROGRAM,
    )
    return contain_sgr(clipped)


def fit_text(text: str, columns: int, *, ellipsis: Segment) -> str:
    """Fit text in the available cells, adding an ellipsis only when clipped."""
    if columns <= 0:
        return ""
    if cell_width(text) <= columns:
        return text

    rendered_ellipsis = ellipsis.render()
    ellipsis_width = cell_width(rendered_ellipsis)
    if ellipsis_width >= columns:
        return clip_text(rendered_ellipsis, columns)

    content_columns = columns - ellipsis_width
    while content_columns >= 0:
        candidate = f"{clip_text(text, content_columns)}{rendered_ellipsis}"
        if cell_width(candidate) <= columns:
            return candidate
        content_columns -= 1
    return clip_text(rendered_ellipsis, columns)


def fit_line(text: str, columns: int, *, suffix: str, ellipsis: Segment) -> str:
    """Fit text beside a right-aligned suffix that must stay intact."""
    if not suffix:
        return fit_text(text, columns, ellipsis=ellipsis)
    if cell_width(text):
        suffix = " " + suffix
    else:
        text = ""
    available = columns - cell_width(suffix)
    if available < 0:
        return clip_text(ellipsis.render(), columns)
    fitted = fit_text(text, available, ellipsis=ellipsis)
    return fitted + " " * (available - cell_width(fitted)) + suffix

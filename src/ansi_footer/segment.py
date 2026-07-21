# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal, Self

import wcwidth

from ansi_footer.ansi import reset_format

_CONTROL_CODES: Literal["parse"] = "parse"
_TAB_SIZE = 8
_AMBIGUOUS_WIDTH = 1
_TERM_PROGRAM = False
_ANSI_INTRODUCERS = frozenset(("\033", "\x90", "\x98", "\x9b", "\x9d", "\x9e", "\x9f"))
_SGR_PATTERN = r"(?:\033\[|\x9b)[0-9:;]*m"
_SGR = re.compile(_SGR_PATTERN)
_SGR_WRAPPER = re.compile(f"(?:{_SGR_PATTERN})*")
_FULL_SGR_RESET = re.compile(r"(?:\033\[|\x9b)(?:0)?m")
_SGR_RESET = reset_format()


def _require_sgr_wrapper(value: str, *, name: str) -> None:
    if _SGR_WRAPPER.fullmatch(value) is None:
        raise ValueError(f"{name} must contain only complete SGR sequences")


@dataclass(frozen=True)
class Segment:
    """Plain text with optional SGR formatting wrappers."""

    text: str
    prefix: str = ""
    suffix: str = ""

    def __post_init__(self) -> None:
        if any(character in _ANSI_INTRODUCERS for character in self.text):
            raise ValueError("Segment.text must not contain ANSI control introducers")
        _require_sgr_wrapper(self.prefix, name="Segment.prefix")
        _require_sgr_wrapper(self.suffix, name="Segment.suffix")

    def render(self) -> str:
        if not self.prefix and not self.suffix:
            return self.text
        return contain_sgr(f"{self.prefix}{self.text}{self.suffix}")

    def repeat(self, count: int) -> str:
        if count <= 0:
            return ""
        text = self.text * count
        if not self.prefix and not self.suffix:
            return text
        return contain_sgr(f"{self.prefix}{text}{self.suffix}")

    def with_format(self, prefix: str = "", suffix: str = "") -> Self:
        return replace(self, prefix=prefix, suffix=suffix)


def content_segment(content: object, /) -> Segment:
    if isinstance(content, Segment):
        return content
    return Segment(str(content))


def render_segments(segments: Iterable[Segment]) -> str:
    return "".join(segment.render() for segment in segments)


def cell_width(text: str) -> int:
    return wcwidth.width(
        text,
        control_codes=_CONTROL_CODES,
        tabsize=_TAB_SIZE,
        ambiguous_width=_AMBIGUOUS_WIDTH,
        term_program=_TERM_PROGRAM,
    )


def contain_sgr(text: str) -> str:
    sgr_sequences = _SGR.findall(text)
    if sgr_sequences and not _FULL_SGR_RESET.fullmatch(sgr_sequences[-1]):
        return f"{text}{_SGR_RESET}"
    return text


def clip_text(text: str, columns: int) -> str:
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
    if columns <= 0:
        return ""
    if cell_width(text) <= columns:
        return text

    rendered_ellipsis = contain_sgr(ellipsis.render())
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

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Self

from ansi_footer._validation import require_non_negative_int


@dataclass(frozen=True)
class Span:
    text: str
    width: int = 0
    prefix: str = ""
    suffix: str = ""
    truncatable: bool = False

    def __post_init__(self) -> None:
        require_non_negative_int(self.width, "width")

    def render(self) -> str:
        if not self.prefix and not self.suffix:
            return self.text
        return f"{self.prefix}{self.text}{self.suffix}"

    def repeat(self, count: int) -> str:
        if count <= 0:
            return ""
        text = self.text * count
        if not self.prefix and not self.suffix:
            return text
        return f"{self.prefix}{text}{self.suffix}"

    def visible_width(self) -> int:
        if self.width > 0:
            return self.width
        return len(self.text)

    def truncated(self, width: int) -> Self:
        width = require_non_negative_int(width, "width")
        return replace(self, text=self.text[:width], width=width)

    def with_format(self, prefix: str = "", suffix: str = "") -> Self:
        return replace(self, prefix=prefix, suffix=suffix)


def render_spans(spans: Iterable[Span]) -> str:
    return "".join(span.render() for span in spans)


def _content_span(
    content: object,
    /,
    *,
    width: int | None = None,
    name: str = "width",
) -> Span:
    if isinstance(content, Span):
        if width is None:
            return replace(content, truncatable=True)
        return replace(
            content,
            width=require_non_negative_int(width, name),
            truncatable=True,
        )

    resolved_width = 0 if width is None else require_non_negative_int(width, name)
    return Span(str(content), width=resolved_width, truncatable=True)


def spans_width(spans: Iterable[Span]) -> int:
    return sum(span.visible_width() for span in spans)


def fit_spans(spans: Iterable[Span], columns: int, *, ellipsis: Span) -> str:
    text, _ = fit_spans_with_width(spans, columns, ellipsis=ellipsis)
    return text


def fit_spans_with_width(
    spans: Iterable[Span],
    columns: int,
    *,
    ellipsis: Span,
) -> tuple[str, int]:
    if columns <= 0:
        return "", 0

    span_list = list(spans)
    total_width = spans_width(span_list)
    if total_width <= columns:
        return render_spans(span_list), total_width

    ellipsis_width = ellipsis.visible_width()
    use_ellipsis = columns >= ellipsis_width
    target_width = columns - ellipsis_width if use_ellipsis else columns

    parts: list[str] = []
    used_width = 0

    for span in span_list:
        span_width = span.visible_width()
        if span_width == 0:
            parts.append(span.render())
            continue
        if used_width + span_width <= target_width:
            parts.append(span.render())
            used_width += span_width
            continue

        remaining_width = target_width - used_width
        if remaining_width > 0 and span.truncatable:
            truncated = span.truncated(remaining_width)
            parts.append(truncated.render())
            used_width += truncated.visible_width()
        break

    if use_ellipsis:
        parts.append(ellipsis.render())
        used_width += ellipsis_width

    return "".join(parts), used_width

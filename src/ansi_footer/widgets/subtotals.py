# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show mutually exclusive results as one stacked progress bar."""

from collections.abc import Mapping
from threading import RLock
from typing import Optional

from ansi_footer._validation import require_non_negative_int
from ansi_footer.segment import Segment, cell_width, contain_sgr, content_segment
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._bars import bar_cells


class Subtotals:
    """Split a fixed amount of work into mutually exclusive categories.

    `total` may be zero. Supply at least one category name mapped to a
    visible marker, in display order. A formatted `Segment` colors the
    corresponding section of the bar. Pending work leaves the track empty.
    The application tracks item identities and decides how to classify them.
    Subtotals have no task state, so they do not affect a group's outcome.

        >>> from ansi_footer import Subtotals
        >>> checks = Subtotals(total=5, categories={"ok": "+", "failed": "-"})
        >>> checks.advance("failed", 3)
        >>> checks.move("failed", "ok", 2)
        >>> checks.counts
        {'ok': 2, 'failed': 1}
    """

    def __init__(self, *, total: int, categories: Mapping[str, object]) -> None:
        self._total = require_non_negative_int(total, "total")
        if not categories:
            raise ValueError("at least one category is required")
        self._markers = {
            name: content_segment(marker) for name, marker in categories.items()
        }
        for marker in self._markers.values():
            if not cell_width(marker.render()):
                raise ValueError("each category needs a visible marker")
        self._counts = dict.fromkeys(self._markers, 0)
        self._lock = RLock()

    @property
    def total(self) -> int:
        """Return the size of the batch, including unclassified items."""
        return self._total

    @property
    def counts(self) -> dict[str, int]:
        """Return a snapshot in display order."""
        with self._lock:
            return self._counts.copy()

    @property
    def current(self) -> int:
        """Return the number of classified items across all categories."""
        with self._lock:
            return sum(self._counts.values())

    def advance(self, category: str, amount: int = 1) -> None:
        """Classify new items. Exceeding the total raises `ValueError`.

        An unknown category raises `KeyError`. Amounts must be non-negative
        integers. Invalid updates leave the counts unchanged.
        """
        amount = require_non_negative_int(amount, "amount")
        with self._lock:
            if self.current + amount > self._total:
                raise ValueError("advance would exceed total")
            self._counts[category] += amount

    def move(self, source: str, target: str, amount: int = 1) -> None:
        """Reclassify items atomically, preserving the completed count.

        Both categories must exist. Moving more than the source contains
        raises `ValueError`.
        """
        amount = require_non_negative_int(amount, "amount")
        with self._lock:
            if amount > self._counts[source]:
                raise ValueError("move would exceed the source count")
            self._counts[target] += amount
            self._counts[source] -= amount

    def view(
        self, columns: int, style: Style, *, animation_step: Optional[int] = None
    ) -> list[str]:
        """Render a snapshot, dropping the bar before the legend on narrow rows."""
        with self._lock:
            results = tuple(
                (self._markers[name], count) for name, count in self._counts.items()
            )
        return [_subtotal_line(results, self._total, columns, style)]


_Results = tuple[tuple[Segment, int], ...]


def _subtotal_line(results: _Results, total: int, columns: int, style: Style) -> str:
    if columns <= 0:
        return ""
    digits = len(str(total))
    current = sum(count for _, count in results)
    ratio = f"{current:{digits}}/{total}"
    # Keep zero counts in place without coloring a failure that hasn't occurred.
    labels = [
        f"{marker.render() if count else marker.text} {count:{digits}}"
        for marker, count in results
    ]
    legend = "  ".join([*labels, ratio])
    legend_width = cell_width(legend)
    if legend_width > columns:
        return ratio if len(ratio) <= columns else style.ellipsis.render()

    bar = style.progress
    opening, closing = bar.open.render(), bar.close.render()
    width = columns - legend_width - 2 - cell_width(opening + closing)
    if not total or width < len(results) + 1:
        return legend
    track = _stacked_bar(results, current, total, width, bar)
    return f"{opening}{track}{closing}  {legend}"


def _stacked_bar(
    results: _Results, current: int, total: int, width: int, bar: ProgressStyle
) -> str:
    """Round cumulative boundaries so adjacent colors meet at a single cell edge."""
    solid, head, empty = bar_cells(current, total, width)
    parts = []
    classified = end = 0
    for marker, count in results:
        if not count:
            continue
        classified += count
        boundary = min(solid, (classified * width + total // 2) // total)
        cells = bar.filled.text * (boundary - end)
        if head and classified == current:
            cells += bar.head.render()
        if cells:
            parts.append(contain_sgr(marker.prefix + cells + marker.suffix))
        end = boundary
    return "".join(parts) + bar.empty.repeat(empty)

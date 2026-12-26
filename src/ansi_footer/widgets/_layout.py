# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Resolve slots and measure siblings before rendering a widget tree."""

from collections.abc import Sequence
from inspect import getattr_static
from typing import Optional, Union

from ansi_footer._widget import Widget
from ansi_footer.style import Style
from ansi_footer.widgets._bars import ProgressRow, progress_lines
from ansi_footer.widgets.progress import Progress
from ansi_footer.widgets.slot import Slot

FrameChild = Union[Widget, ProgressRow]


def uses_builtin_view(widget: Widget, base: type[Widget]) -> bool:
    """Only bypass view() when neither the class nor the instance replaces it."""
    return getattr_static(widget, "view", None) is base.view


def snapshot_children(widgets: list[Widget]) -> list[Widget]:
    """Resolve each slot once for the current frame or group outcome."""
    children: list[Widget] = []
    for widget in widgets:
        child = widget._snapshot() if isinstance(widget, Slot) else widget
        if child is not None:
            children.append(child)
    return children


def view_children(
    widgets: Sequence[FrameChild],
    columns: int,
    style: Style,
    animation_step: Optional[int],
) -> list[list[str]]:
    """Measure sibling progress bars together without calling any view twice."""
    blocks: list[list[str]] = []
    bars: dict[int, ProgressRow] = {}
    for widget in widgets:
        if isinstance(widget, Progress) and uses_builtin_view(widget, Progress):
            widget = widget._row(style, animation_step)
        if isinstance(widget, ProgressRow):
            bars[len(blocks)] = widget
            blocks.append([])
        else:
            lines = widget.view(columns, style, animation_step=animation_step)
            if lines:
                blocks.append(lines)

    if bars:
        rendered = progress_lines(list(bars.values()), columns, style)
        for index, line in zip(bars, rendered):
            blocks[index].append(line)
    return blocks

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from collections.abc import Generator
from contextlib import contextmanager
from enum import Enum, auto
from math import isfinite
from numbers import Real
from threading import RLock
from typing import Optional

from ansi_footer._widget import Widget, WidgetT
from ansi_footer.segment import Segment, cell_width, clip_text, fit_text
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import format_eta
from ansi_footer.widgets._eta import eta_segments
from ansi_footer.widgets._layout import snapshot_children, view_children
from ansi_footer.widgets._state import StatusState
from ansi_footer.widgets.status import Status


class GroupEtaMode(Enum):
    NONE = auto()
    PARALLEL = auto()


class _GroupBase:
    """Shared implementation for nested live widget groups.

    `text` has the same meaning as in `Text` and `Status`. `show_elapsed`
    controls the right-side elapsed time counter on the group status line.
    `show_marker` controls the group status marker. Child widgets keep their own
    marker policy and elapsed counters.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_marker: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        self._status = Status(
            text,
            show_marker=show_marker,
            show_elapsed=show_elapsed,
        )
        self._widgets: list[Widget] = []
        self._lock = RLock()
        self._finishing = False

    @property
    def state(self) -> StatusState:
        return self._status.state

    def add(self, widget: WidgetT) -> WidgetT:
        with self._lock:
            self._require_running()
            self._widgets.append(widget)
        return widget

    def update(self, text: object, /) -> None:
        with self._lock:
            self._require_not_finishing()
            self._status.update(text)

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        with self._lock:
            self._require_not_finishing()
            widgets = snapshot_children(self._widgets)
            lines = self._status._view_with_eta(
                columns,
                self._status_eta(widgets, style),
                style,
                animation_step=animation_step,
            )

        tree_columns = cell_width(style.tree.branch.render())
        child_columns = max(0, columns - tree_columns)

        visible_children = view_children(widgets, child_columns, style, animation_step)

        for index, child_lines in enumerate(visible_children):
            is_last = index == len(visible_children) - 1
            first_prefix = style.tree.last if is_last else style.tree.branch
            next_prefix = style.tree.indent if is_last else style.tree.continuation

            for child_index, line in enumerate(child_lines):
                prefix = first_prefix if child_index == 0 else next_prefix
                lines.append(_prefixed_line(prefix, line, columns, style))

        return lines

    def _status_eta(self, widgets: list[Widget], style: Style) -> list[Segment]:
        return []

    def _require_running(self) -> None:
        self._require_not_finishing()
        if self._status.state is not StatusState.RUNNING:
            raise RuntimeError("finished widgets cannot be changed")

    def _require_not_finishing(self) -> None:
        if self._finishing:
            raise RuntimeError("group finish is in progress")

    @contextmanager
    def _finish_transition(self) -> Generator[None, None, None]:
        with self._lock:
            self._require_running()
            self._finishing = True
            try:
                yield
            finally:
                self._finishing = False


class Group(_GroupBase):
    """Visual group whose outcome is chosen by the application."""

    def finish_as_success(self) -> None:
        with self._finish_transition():
            self._status.finish_as_success()

    def finish_as_failure(self) -> None:
        with self._finish_transition():
            self._status.finish_as_failure()

    def finish_as_interrupted(self) -> None:
        with self._finish_transition():
            self._status.finish_as_interrupted()


class _AggregateGroup(_GroupBase):
    """Derive the outcome from child states. Parallel ETA is opt-in."""

    _require_all: bool

    def __init__(
        self,
        text: object = "",
        *,
        eta_mode: GroupEtaMode = GroupEtaMode.NONE,
        show_marker: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        if not isinstance(eta_mode, GroupEtaMode):
            raise TypeError("eta_mode must be a GroupEtaMode")
        super().__init__(text, show_marker=show_marker, show_elapsed=show_elapsed)
        self._eta_mode = eta_mode

    def finish(self) -> None:
        """Close the group once all participating children have finished."""
        with self._finish_transition():
            children = _stateful_children(snapshot_children(self._widgets))
            states = [state for _, state in children]
            if not states:
                raise RuntimeError("group has no stateful widgets")
            if StatusState.RUNNING in states:
                raise RuntimeError("running child widgets cannot determine group state")

            succeeds = all if self._require_all else any
            if succeeds(state is StatusState.SUCCESS for state in states):
                self._status.finish_as_success()
            elif StatusState.FAILURE in states:
                self._status.finish_as_failure()
            else:
                self._status.finish_as_interrupted()

    def _has_live_eta(self) -> bool:
        return (
            self._eta_mode is GroupEtaMode.PARALLEL
            and self.state is StatusState.RUNNING
        )

    def eta_seconds(self) -> Optional[float]:
        with self._lock:
            self._require_not_finishing()
            if not self._has_live_eta():
                return None
            return self._aggregate_eta(snapshot_children(self._widgets))

    def _status_eta(self, widgets: list[Widget], style: Style) -> list[Segment]:
        if self._eta_mode is GroupEtaMode.NONE:
            return []
        # A closed group retains the timer columns without consulting its children.
        remaining = (
            self._aggregate_eta(widgets) if self.state is StatusState.RUNNING else None
        )
        return eta_segments(style.eta, format_eta(remaining))

    def _aggregate_eta(self, widgets: list[Widget]) -> Optional[float]:
        children = _stateful_children(widgets)
        running = [widget for widget, state in children if state is StatusState.RUNNING]
        if children and not running:
            return 0
        values = (eta for widget in running if (eta := _eta_for(widget)) is not None)
        estimate = max if self._require_all else min
        return estimate(values, default=None)


class GroupAll(_AggregateGroup):
    """Require every stateful child to succeed. Parallel ETA uses the slowest."""

    _require_all = True


class GroupAny(_AggregateGroup):
    """Require at least one success. Parallel ETA uses the fastest alternative."""

    _require_all = False


def _prefixed_line(
    prefix: Segment,
    line: str,
    columns: int,
    style: Style,
) -> str:
    prefix_text = prefix.render()
    prefix_columns = cell_width(prefix_text)
    if columns < prefix_columns:
        return fit_text(prefix_text, columns, ellipsis=style.ellipsis)

    composed = f"{prefix_text}{line}"
    if cell_width(composed) <= columns:
        return composed

    remaining_columns = columns - prefix_columns
    ellipsis = clip_text(style.ellipsis.render(), remaining_columns)
    fallback = f"{prefix_text}{ellipsis}"
    if cell_width(fallback) <= columns:
        return fallback
    return prefix_text


def _stateful_children(widgets: list[Widget]) -> list[tuple[Widget, StatusState]]:
    return [
        (widget, state)
        for widget in widgets
        if isinstance(state := getattr(widget, "state", None), StatusState)
    ]


def _eta_for(widget: Widget) -> Optional[float]:
    eta_seconds = getattr(widget, "eta_seconds", None)
    if not callable(eta_seconds):
        return None
    eta = eta_seconds()
    if eta is None:
        return None
    if isinstance(eta, bool) or not isinstance(eta, Real):
        raise TypeError("eta_seconds() must return a real number or None")
    value = float(eta)
    if not isfinite(value) or value < 0:
        raise ValueError(
            "eta_seconds() must return a finite non-negative real number or None"
        )
    return value

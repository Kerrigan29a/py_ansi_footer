# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from collections.abc import Generator, Iterable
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
            widgets = list(self._widgets)
            status_suffix = self._status_suffix(widgets, style)

        lines = self._status._view_with_suffix(
            columns,
            status_suffix,
            style,
            animation_step=animation_step,
        )
        tree_columns = cell_width(style.tree.branch.render())
        child_columns = max(0, columns - tree_columns)

        visible_children: list[list[str]] = []
        for widget in widgets:
            child_lines = widget.view(
                child_columns,
                style,
                animation_step=animation_step,
            )
            if child_lines:
                visible_children.append(child_lines)

        for index, child_lines in enumerate(visible_children):
            is_last = index == len(visible_children) - 1
            first_prefix = style.tree.last if is_last else style.tree.branch
            next_prefix = style.tree.indent if is_last else style.tree.continuation

            for child_index, line in enumerate(child_lines):
                prefix = first_prefix if child_index == 0 else next_prefix
                lines.append(_prefixed_line(prefix, line, columns, style))

        return lines

    def _status_suffix(self, widgets: list[Widget], style: Style) -> list[Segment]:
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

    def _finished_stateful_children(self) -> list[tuple[Widget, StatusState]]:
        children = _stateful_children(self._widgets)
        if not children:
            raise RuntimeError("group has no stateful widgets")
        if any(state is StatusState.RUNNING for _, state in children):
            raise RuntimeError("running child widgets cannot determine group state")
        return children


class Group(_GroupBase):
    """Stateful visual group for nested live widgets."""

    def finish_as_success(self) -> None:
        with self._finish_transition():
            self._status.finish_as_success()

    def finish_as_failure(self) -> None:
        with self._finish_transition():
            self._status.finish_as_failure()

    def finish_as_interrupted(self) -> None:
        with self._finish_transition():
            self._status.finish_as_interrupted()

    def finish_as_all_success(self) -> None:
        with self._finish_transition():
            children = self._finished_stateful_children()
            _finish_status(self._status, children, require_all=True)

    def finish_as_any_success(self) -> None:
        with self._finish_transition():
            children = self._finished_stateful_children()
            _finish_status(self._status, children, require_all=False)


class _AggregateGroup(_GroupBase):
    """Fixed success policy with a matching parallel ETA estimate."""

    _require_all: bool
    _eta_mode = GroupEtaMode.PARALLEL
    _final_eta_seconds: Optional[float] = None

    def finish(self) -> None:
        with self._finish_transition():
            children = self._finished_stateful_children()
            # Query providers before committing the transition so it can be retried.
            final_eta = self._aggregate_eta(widget for widget, _ in children)
            _finish_status(self._status, children, require_all=self._require_all)
            self._final_eta_seconds = final_eta

    def eta_seconds(self) -> Optional[float]:
        with self._lock:
            self._require_not_finishing()
            return self._eta_seconds(self._widgets)

    def _status_suffix(self, widgets: list[Widget], style: Style) -> list[Segment]:
        if self._eta_mode is GroupEtaMode.NONE:
            return []
        eta = self._eta_seconds(widgets)
        if eta is None and self.state is not StatusState.RUNNING:
            eta = 0
        return eta_segments(style.eta, format_eta(eta))

    def _eta_seconds(self, widgets: list[Widget]) -> Optional[float]:
        if self._eta_mode is GroupEtaMode.NONE:
            return None
        if self.state is not StatusState.RUNNING:
            return self._final_eta_seconds

        children = _stateful_children(widgets)
        running = [widget for widget, state in children if state is StatusState.RUNNING]
        if children and not running:
            return 0
        return self._aggregate_eta(running)

    def _aggregate_eta(self, widgets: Iterable[Widget]) -> Optional[float]:
        if self._eta_mode is GroupEtaMode.NONE:
            return None
        values = (eta for widget in widgets if (eta := _eta_for(widget)) is not None)
        if self._require_all:
            return max(values, default=None)
        return min(values, default=None)


class GroupAll(_AggregateGroup):
    """Group that succeeds only when all stateful children succeed.

    `eta_mode` is explicit because aggregate ETA is only meaningful when the
    children run in parallel. Use `GroupEtaMode.NONE` for serial execution or
    any other case where aggregate ETA would be misleading.
    """

    _require_all = True

    def __init__(
        self,
        text: object = "",
        *,
        eta_mode: GroupEtaMode,
        show_marker: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        if not isinstance(eta_mode, GroupEtaMode):
            raise TypeError("eta_mode must be a GroupEtaMode")
        super().__init__(
            text,
            show_marker=show_marker,
            show_elapsed=show_elapsed,
        )
        self._eta_mode = eta_mode


class GroupAny(_AggregateGroup):
    """Group that succeeds when any stateful child succeeds.

    `GroupAny` ETA assumes parallel alternatives. It uses the minimum known
    child ETA because the group can finish when the first alternative succeeds.
    """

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


def _finish_status(
    status: Status,
    children: list[tuple[Widget, StatusState]],
    *,
    require_all: bool,
) -> None:
    succeeds = all if require_all else any
    if succeeds(state is StatusState.SUCCESS for _, state in children):
        status.finish_as_success()
    elif any(state is StatusState.FAILURE for _, state in children):
        status.finish_as_failure()
    else:
        status.finish_as_interrupted()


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

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from enum import Enum, auto
from numbers import Real
from threading import RLock
from typing import Protocol, TypeVar

from ansi_footer.segment import Segment, cell_width, clip_text, contain_sgr, fit_text
from ansi_footer.style import Style
from ansi_footer.widgets._eta import eta_segments
from ansi_footer.widgets._elapsed import format_eta
from ansi_footer.widgets._state import StatusState
from ansi_footer.widgets.status import Status


class Widget(Protocol):
    def view(self, columns: int, style: Style) -> list[str]: ...


class GroupEtaMode(Enum):
    NONE = auto()
    PARALLEL = auto()


WidgetT = TypeVar("WidgetT", bound=Widget)


class _GroupBase:
    """Shared implementation for nested live widget groups.

    `text` has the same meaning as in `Text` and `Status`. `show_elapsed`
    controls the right-side elapsed time counter on the group status line.
    Child widgets keep their own elapsed counters.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_elapsed: bool = True,
    ) -> None:
        self._status = Status(text, show_elapsed=show_elapsed)
        self._widgets: list[Widget] = []
        self._lock = RLock()

    @property
    def state(self) -> StatusState:
        return self._status.state

    def add(self, widget: WidgetT) -> WidgetT:
        with self._lock:
            if self._status.state is not StatusState.RUNNING:
                raise RuntimeError("finished widgets cannot be changed")
            self._widgets.append(widget)
        return widget

    def update(self, text: object, /) -> None:
        with self._lock:
            self._status.update(text)

    def view(self, columns: int, style: Style) -> list[str]:
        with self._lock:
            widgets = list(self._widgets)
            status_suffix = self._status_suffix(widgets, style)

        lines = self._status._view_with_suffix(
            columns,
            status_suffix,
            style,
        )
        tree_columns = cell_width(style.tree.branch.render())
        child_columns = max(0, columns - tree_columns)

        for index, widget in enumerate(widgets):
            is_last = index == len(widgets) - 1
            first_prefix = style.tree.last if is_last else style.tree.branch
            next_prefix = style.tree.indent if is_last else style.tree.continuation
            child_lines = widget.view(child_columns, style)

            for child_index, line in enumerate(child_lines):
                prefix = first_prefix if child_index == 0 else next_prefix
                lines.append(_prefixed_line(prefix, line, columns, style))

        return lines

    def _status_suffix(self, widgets: list[Widget], style: Style) -> list[Segment]:
        return []

    def _finish_as_all_success(self) -> None:
        with self._lock:
            states = _finished_states(self._widgets)
            if all(state is StatusState.SUCCESS for state in states):
                self._status.finish_as_success()
            elif any(state is StatusState.FAILURE for state in states):
                self._status.finish_as_failure()
            else:
                self._status.finish_as_interrupted()

    def _finish_as_any_success(self) -> None:
        with self._lock:
            states = _finished_states(self._widgets)
            if any(state is StatusState.SUCCESS for state in states):
                self._status.finish_as_success()
            elif any(state is StatusState.FAILURE for state in states):
                self._status.finish_as_failure()
            else:
                self._status.finish_as_interrupted()


class Group(_GroupBase):
    """Stateful visual group for nested live widgets."""

    def finish_as_all_success(self) -> None:
        self._finish_as_all_success()

    def finish_as_any_success(self) -> None:
        self._finish_as_any_success()


class GroupAll(_GroupBase):
    """Group that succeeds only when all stateful children succeed.

    `eta_mode` is explicit because aggregate ETA is only meaningful when the
    children run in parallel. Use `GroupEtaMode.NONE` for serial execution or
    any other case where aggregate ETA would be misleading.
    """

    def __init__(
        self,
        text: object = "",
        *,
        eta_mode: GroupEtaMode,
        show_elapsed: bool = True,
    ) -> None:
        if not isinstance(eta_mode, GroupEtaMode):
            raise TypeError("eta_mode must be a GroupEtaMode")
        super().__init__(text, show_elapsed=show_elapsed)
        self._eta_mode = eta_mode
        self._last_eta_seconds: float | None = None

    def finish(self) -> None:
        with self._lock:
            self._cache_current_eta(self._widgets)
            self._finish_as_all_success()

    def eta_seconds(self) -> float | None:
        with self._lock:
            return self._eta_seconds(self._widgets)

    def _status_suffix(self, widgets: list[Widget], style: Style) -> list[Segment]:
        if self._eta_mode is GroupEtaMode.NONE:
            return []
        return _eta_suffix(self._eta_seconds(widgets), style)

    def _eta_seconds(self, widgets: list[Widget]) -> float | None:
        if self._status.state is not StatusState.RUNNING:
            return self._last_eta_seconds
        eta = _all_eta_seconds(widgets, self._eta_mode)
        if eta is not None:
            self._last_eta_seconds = eta
        return eta

    def _cache_current_eta(self, widgets: list[Widget]) -> None:
        eta = _all_eta_seconds(widgets, self._eta_mode)
        if _should_cache_eta(widgets, eta, self._last_eta_seconds):
            self._last_eta_seconds = eta


class GroupAny(_GroupBase):
    """Group that succeeds when any stateful child succeeds.

    `GroupAny` ETA assumes parallel alternatives. It uses the minimum known
    child ETA because the group can finish when the first alternative succeeds.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_elapsed: bool = True,
    ) -> None:
        super().__init__(text, show_elapsed=show_elapsed)
        self._last_eta_seconds: float | None = None

    def finish(self) -> None:
        with self._lock:
            self._cache_current_eta(self._widgets)
            self._finish_as_any_success()

    def eta_seconds(self) -> float | None:
        with self._lock:
            return self._eta_seconds(self._widgets)

    def _status_suffix(self, widgets: list[Widget], style: Style) -> list[Segment]:
        return _eta_suffix(self._eta_seconds(widgets), style)

    def _eta_seconds(self, widgets: list[Widget]) -> float | None:
        if self._status.state is not StatusState.RUNNING:
            return self._last_eta_seconds
        eta = _any_eta_seconds(widgets)
        if eta is not None:
            self._last_eta_seconds = eta
        return eta

    def _cache_current_eta(self, widgets: list[Widget]) -> None:
        eta = _any_eta_seconds(widgets)
        if _should_cache_eta(widgets, eta, self._last_eta_seconds):
            self._last_eta_seconds = eta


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

    safe_prefix = contain_sgr(prefix_text)
    remaining_columns = columns - prefix_columns
    ellipsis = clip_text(style.ellipsis.render(), remaining_columns)
    fallback = f"{safe_prefix}{ellipsis}"
    if cell_width(fallback) <= columns:
        return fallback
    return safe_prefix


def _finished_states(widgets: list[Widget]) -> list[StatusState]:
    states = [state for widget in widgets if (state := _state_for(widget)) is not None]
    if not states:
        raise RuntimeError("group has no stateful widgets")
    if any(state is StatusState.RUNNING for state in states):
        raise RuntimeError("running child widgets cannot determine group state")
    return states


def _state_for(widget: Widget) -> StatusState | None:
    state = getattr(widget, "state", None)
    if not isinstance(state, StatusState):
        return None
    return state


def _eta_suffix(eta_seconds: float | None, style: Style) -> list[Segment]:
    eta = format_eta(eta_seconds)
    return eta_segments(style.eta, eta)


def _all_eta_seconds(
    widgets: list[Widget],
    eta_mode: GroupEtaMode,
) -> float | None:
    if eta_mode is GroupEtaMode.NONE:
        return None

    values = _known_running_eta_values(widgets)
    if not values:
        return _no_running_stateful_eta(widgets)
    return max(values)


def _any_eta_seconds(widgets: list[Widget]) -> float | None:
    values = _known_running_eta_values(widgets)
    if not values:
        return _no_running_stateful_eta(widgets)
    return min(values)


def _known_running_eta_values(widgets: list[Widget]) -> list[float]:
    values: list[float] = []
    for widget in widgets:
        if _state_for(widget) is not StatusState.RUNNING:
            continue
        eta = _eta_for(widget)
        if eta is not None:
            values.append(eta)
    return values


def _no_running_stateful_eta(widgets: list[Widget]) -> float | None:
    has_stateful = False
    for widget in widgets:
        state = _state_for(widget)
        if state is None:
            continue
        has_stateful = True
        if state is StatusState.RUNNING:
            return None
    if has_stateful:
        return 0
    return None


def _should_cache_eta(
    widgets: list[Widget],
    eta: float | None,
    previous_eta: float | None,
) -> bool:
    if eta is None:
        return False
    if eta == 0 and previous_eta is not None and not _has_running_stateful(widgets):
        return False
    return True


def _has_running_stateful(widgets: list[Widget]) -> bool:
    for widget in widgets:
        if _state_for(widget) is StatusState.RUNNING:
            return True
    return False


def _eta_for(widget: Widget) -> float | None:
    eta_seconds = getattr(widget, "eta_seconds", None)
    if not callable(eta_seconds):
        return None
    eta = eta_seconds()
    if eta is None:
        return None
    if isinstance(eta, bool) or not isinstance(eta, Real):
        raise TypeError("eta_seconds() must return a real number or None")
    return float(eta)

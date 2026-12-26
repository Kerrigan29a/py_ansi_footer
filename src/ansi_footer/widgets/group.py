# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Tree layout, explicit task outcomes and aggregate outcomes."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from inspect import getattr_static
from threading import RLock, get_ident
from typing import Optional, TypeVar

from ansi_footer._validation import validate_eta_seconds
from ansi_footer._widget import Widget, WidgetT
from ansi_footer.segment import Segment, cell_width, clip_text, fit_text
from ansi_footer.style import Style
from ansi_footer.widgets._bars import ProgressRow
from ansi_footer.widgets._elapsed import render_eta
from ansi_footer.widgets._layout import (
    FrameChild,
    snapshot_children,
    uses_builtin_view,
    view_children,
)
from ansi_footer.widgets._state import StatusState, UNFINISHED
from ansi_footer.widgets.progress import Progress
from ansi_footer.widgets.status import Status, _StatusRow

_GroupT = TypeVar("_GroupT", bound="_GroupBase")
_MISSING = object()


class GroupEtaMode(Enum):
    """Choose how an aggregate group estimates its remaining time."""

    #: Hide the group estimate and report no remaining time to a parent.
    NONE = auto()
    #: Predict the end of parallel work using the longest known duration.
    PARALLEL = auto()
    #: Predict the next completion using the shortest known duration.
    NEXT_COMPLETION = auto()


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
        self._finishing_thread: Optional[int] = None

    @property
    def state(self) -> StatusState:
        """Return the header's state. Child updates alone never close a group."""
        return self._status.state

    def start(self: _GroupT) -> _GroupT:
        """Start the pending heading and return this group.

        Children keep their states. A running or finished group raises
        `RuntimeError` on a second start.
        """
        with self._lock:
            self._require_not_finishing()
            self._status.start()
        return self

    def add(self, widget: WidgetT) -> WidgetT:
        """Append a child without starting either task and return the child."""
        with self._lock:
            self._require_open()
            self._widgets.append(widget)
        return widget

    def update(self, text: object, /) -> None:
        """Change the heading of a pending or running group, keeping its children."""
        content = self._status._prepare_content(text)
        with self._lock:
            self._require_not_finishing()
            self._status._replace_content(content)

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Render the heading and visible subtrees within the column budget.

        Resolve each occurrence of a slot once per frame. Progress bars
        at the same level share columns unless they override `view()`.
        Nested groups measure their own children. A failed child view
        leaves this heading's previous ETA width intact.
        """
        frame = self._frame(style, animation_step)
        return frame.view(columns, style, animation_step=animation_step)

    def _snapshot(
        self, style: Style, animation_step: Optional[int]
    ) -> tuple[_StatusRow, list[Widget]]:
        with self._lock:
            self._require_not_finishing(read_only=True)
            heading = self._status._row(style, animation_step)
            widgets = self._widgets.copy()
        return heading, snapshot_children(widgets)

    def _frame(self, style: Style, animation_step: Optional[int]) -> "_GroupFrame":
        heading, widgets = self._snapshot(style, animation_step)
        return _GroupFrame(heading, widgets)

    def _require_open(self) -> None:
        self._require_not_finishing()
        if self._status.state not in UNFINISHED:
            raise RuntimeError("finished widgets cannot be changed")

    def _require_not_finishing(self, *, read_only: bool = False) -> None:
        # A renderer may observe an ongoing finish. A child state getter
        # must not recursively trigger another observation on its own thread.
        owner = self._finishing_thread
        if owner is not None and (not read_only or owner == get_ident()):
            raise RuntimeError("group finish is in progress")


class Group(_GroupBase):
    """Organize widgets under a heading with an explicit outcome.

    `show_marker` and `show_elapsed` apply to the heading. The application
    may finish the group independently of any child. This is useful when
    a failed optional step can be recovered.
    """

    def finish_as_success(self) -> None:
        """Mark the group successful, leaving all children unchanged."""
        with self._lock:
            self._status.finish_as_success()

    def finish_as_failure(self) -> None:
        """Mark the group failed without stopping the child tasks."""
        with self._lock:
            self._status.finish_as_failure()

    def finish_as_interrupted(self) -> None:
        """Mark the group interrupted without propagating cancellation."""
        with self._lock:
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
        self._last_display_eta: Optional[float] = None

    def finish(self) -> None:
        """Record the outcome from one snapshot of participating child states.

        Children with a `StatusState` participate, including nested groups
        and current slot occupants. If the success condition fails, a failure
        takes precedence over interruption. Raise `RuntimeError` when no
        child participates, a participant is pending or running, or the
        group is closed. If reading a child's state raises, the error
        propagates and the group stays open for a later attempt.
        """
        with self._lock:
            self._require_open()
            widgets = self._widgets.copy()
            self._finishing_thread = get_ident()
        try:
            children = _stateful_children(snapshot_children(widgets))
            states = [state for _, state in children]
            self._status._finish(_outcome(states, require_all=self._require_all))
        finally:
            with self._lock:
                self._finishing_thread = None

    def eta_seconds(self) -> Optional[float]:
        """Return a parallel estimate in seconds or `None` if unavailable.

        A running group in `PARALLEL` mode uses the longest known ETA
        among running participants. `NEXT_COMPLETION` uses the shortest.
        Both modes ignore unknown estimates and return `None` when no
        estimate is available. Once all participants have finished, a
        running group with at least one participant reports zero.
        Empty, pending or closed groups and groups with forecasting
        disabled always return `None`.

        A child without a callable `eta_seconds` has no known estimate.
        Custom estimates must be finite, non-negative real numbers or `None`.
        Errors reading a child's state or estimate propagate to the caller.
        This query never changes the space reserved by the last view.
        """
        with self._lock:
            self._require_not_finishing(read_only=True)
            if (
                self._eta_mode is GroupEtaMode.NONE
                or self._status.state is not StatusState.RUNNING
            ):
                return None
            widgets = self._widgets.copy()
        return self._aggregate_eta(snapshot_children(widgets))

    def _frame(self, style: Style, animation_step: Optional[int]) -> "_GroupFrame":
        heading, widgets = self._snapshot(style, animation_step)
        if self._eta_mode is GroupEtaMode.NONE or heading.state is StatusState.PENDING:
            return _GroupFrame(heading, widgets)

        if heading.state is not StatusState.RUNNING:
            # Measure the hidden suffix with the current style, including days.
            with self._lock:
                previous = self._last_display_eta
            return _GroupFrame(heading, widgets, eta=render_eta(previous, style.eta))

        selected = [_sample(child, style, animation_step) for child in widgets]
        remaining = self._aggregate_eta(selected)
        return _GroupFrame(
            heading,
            selected,
            remaining=remaining,
            eta=render_eta(remaining, style.eta),
            remember_eta=self._remember_eta,
        )

    def _remember_eta(self, remaining: Optional[float]) -> None:
        with self._lock:
            self._last_display_eta = remaining

    def _aggregate_eta(self, widgets: Sequence[FrameChild]) -> Optional[float]:
        children = _stateful_children(widgets)
        if children and all(state not in UNFINISHED for _, state in children):
            return 0
        values = (
            eta
            for widget, state in children
            if state is StatusState.RUNNING and (eta := _eta_for(widget)) is not None
        )
        estimate = min if self._eta_mode is GroupEtaMode.NEXT_COMPLETION else max
        return estimate(values, default=None)


class GroupAll(_AggregateGroup):
    """Require every participating child to succeed.

    Use `eta_mode=GroupEtaMode.PARALLEL` to show the longest known remaining
    duration. Leave estimates disabled for sequential work. `show_marker`
    and `show_elapsed` apply only to the heading.
    """

    _require_all = True


class GroupAny(_AggregateGroup):
    """Succeed if at least one participant succeeds.

    A first success does not stop the remaining work. Wait for every
    participant to finish or explicitly interrupt the alternatives before
    calling `finish()`. Parallel mode shows the longest known duration.
    For a race, `GroupEtaMode.NEXT_COMPLETION` shows the shortest one.
    The display flags apply only to the heading.

        >>> from ansi_footer import GroupAny, Status, StatusState
        >>> mirrors = GroupAny("Download").start()
        >>> primary = mirrors.add(Status("Primary")).start()
        >>> fallback = mirrors.add(Status("Fallback")).start()
        >>> primary.finish_as_failure()
        >>> fallback.finish_as_success()
        >>> mirrors.finish()
        >>> mirrors.state is StatusState.SUCCESS
        True
    """

    _require_all = False


@dataclass(frozen=True)
class _GroupFrame:
    """A selected subtree used for one occurrence in a single draw."""

    heading: _StatusRow
    widgets: Sequence[FrameChild]
    remaining: Optional[float] = None
    eta: str = ""
    remember_eta: Optional[Callable[[Optional[float]], None]] = None

    @property
    def state(self) -> StatusState:
        return self.heading.state

    def eta_seconds(self) -> Optional[float]:
        return self.remaining

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        lines = [self.heading.render(columns, style, self.eta)]
        tree_columns = cell_width(style.tree.branch.render())
        child_columns = max(0, columns - tree_columns)

        visible_children = view_children(
            self.widgets, child_columns, style, animation_step
        )

        for index, child_lines in enumerate(visible_children):
            is_last = index == len(visible_children) - 1
            first_prefix = style.tree.last if is_last else style.tree.branch
            next_prefix = style.tree.indent if is_last else style.tree.continuation

            for child_index, line in enumerate(child_lines):
                prefix = first_prefix if child_index == 0 else next_prefix
                lines.append(_prefixed_line(prefix, line, columns, style))

        # A failed child view must leave the previous heading width intact.
        if self.remember_eta is not None:
            self.remember_eta(self.remaining)
        return lines


def _outcome(states: list[StatusState], *, require_all: bool) -> StatusState:
    """Decide the group outcome without calling child code or changing state."""
    if not states:
        raise RuntimeError("group has no stateful widgets")
    if any(state in UNFINISHED for state in states):
        raise RuntimeError(
            "pending or running child widgets cannot determine group state"
        )
    succeeds = all if require_all else any
    if succeeds(state is StatusState.SUCCESS for state in states):
        return StatusState.SUCCESS
    if StatusState.FAILURE in states:
        return StatusState.FAILURE
    return StatusState.INTERRUPTED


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


def _sample(widget: Widget, style: Style, step: Optional[int]) -> FrameChild:
    """Share one observation between a child row and its parent headings."""
    if isinstance(widget, Progress) and _uses_builtin_frame(widget, Progress):
        return widget._row(style, step)
    if isinstance(widget, _AggregateGroup) and _uses_builtin_frame(
        widget, _AggregateGroup
    ):
        return widget._frame(style, step)
    return widget


def _uses_builtin_frame(widget: Widget, base: type[Widget]) -> bool:
    """An aggregate snapshot also supplies the state and ETA to its parent."""
    return uses_builtin_view(widget, base) and all(
        getattr_static(widget, name, _MISSING) is getattr_static(base, name)
        for name in ("state", "eta_seconds")
    )


def _read_optional(widget: FrameChild, name: str) -> object:
    """Distinguish a missing attribute from a failing property without reading it twice."""
    try:
        return getattr(widget, name)
    except AttributeError:
        if getattr_static(widget, name, _MISSING) is _MISSING:
            return None
        raise


def _stateful_children(
    widgets: Sequence[FrameChild],
) -> list[tuple[FrameChild, StatusState]]:
    children = []
    for widget in widgets:
        state = _read_optional(widget, "state")
        if isinstance(state, StatusState):
            children.append((widget, state))
    return children


def _eta_for(widget: FrameChild) -> Optional[float]:
    if isinstance(widget, ProgressRow):
        return widget.remaining
    eta_seconds = _read_optional(widget, "eta_seconds")
    if not callable(eta_seconds):
        return None
    return validate_eta_seconds(eta_seconds())

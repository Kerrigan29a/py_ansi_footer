# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Task state transitions shared by status and progress widgets."""

from enum import Enum, auto
from threading import RLock
from typing import Optional, TypeVar

from ansi_footer.segment import Segment, content_segment
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer

_TaskT = TypeVar("_TaskT", bound="StatefulWidget")


class StatusState(Enum):
    """A task waits, runs and records one outcome."""

    #: The task is waiting. Its timer and animation have not started.
    PENDING = auto()
    #: The task can still receive updates, even if its counter has reached the total.
    RUNNING = auto()
    #: The application recorded success.
    SUCCESS = auto()
    #: The application recorded a failure.
    FAILURE = auto()
    #: The task stopped without a success or failure verdict.
    INTERRUPTED = auto()


UNFINISHED = (StatusState.PENDING, StatusState.RUNNING)


class StatefulWidget:
    """Keep state, animation and timing under the same lock as widget content."""

    def __init__(self, *, show_marker: bool, show_elapsed: bool) -> None:
        self._lock = RLock()
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._state = StatusState.PENDING
        self._show_marker = show_marker
        self._standalone_animation_step = 0

    @property
    def state(self) -> StatusState:
        """Return the pending or running state, or the recorded outcome."""
        with self._lock:
            return self._state

    def start(self: _TaskT) -> _TaskT:
        """Start the timer and spinner and return this widget.

        Call once when work begins. Starting a running or finished task
        raises `RuntimeError`. Time spent waiting never counts as work.
        """
        with self._lock:
            if self._state is not StatusState.PENDING:
                raise RuntimeError("only pending tasks can start")
            self._elapsed.start()
            self._state = StatusState.RUNNING
        return self

    def _marker_segment(
        self, style: Style, animation_step: Optional[int]
    ) -> Optional[Segment]:
        if not self._show_marker:
            return None
        if self._state is StatusState.PENDING:
            return style.status.pending
        if self._state is StatusState.SUCCESS:
            return style.status.success
        if self._state is StatusState.FAILURE:
            return style.status.failure
        if self._state is StatusState.INTERRUPTED:
            return style.status.interrupted

        if animation_step is None:
            animation_step = self._standalone_animation_step
            self._standalone_animation_step += 1
        frames = style.status.running
        return frames[animation_step % len(frames)]

    def _require_open(self) -> None:
        if self._state not in UNFINISHED:
            raise RuntimeError("finished widgets cannot be changed")

    def _prepare_content(self, value: object) -> Segment:
        """Skip user conversions on closed tasks. Recheck at commit time."""
        if type(value) is not str and type(value) is not Segment:
            with self._lock:
                self._require_open()
        # A custom __str__ can block or even finish the task.
        return content_segment(value)

    def _finish(self, state: StatusState) -> None:
        with self._lock:
            self._require_open()
            self._state = state
            self._elapsed.stop()

    def finish_as_success(self) -> None:
        """Record success and freeze elapsed time without changing the content."""
        self._finish(StatusState.SUCCESS)

    def finish_as_failure(self) -> None:
        """Record failure and freeze the timer at the current amount of work."""
        self._finish(StatusState.FAILURE)

    def finish_as_interrupted(self) -> None:
        """Record interruption and freeze the timer. The caller stops the work."""
        self._finish(StatusState.INTERRUPTED)

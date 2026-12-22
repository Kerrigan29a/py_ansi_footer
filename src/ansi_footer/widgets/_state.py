# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from enum import Enum, auto
from threading import RLock
from typing import Optional

from ansi_footer.segment import Segment
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer


class StatusState(Enum):
    RUNNING = auto()
    SUCCESS = auto()
    FAILURE = auto()
    INTERRUPTED = auto()


class StatefulWidget:
    """Keep state, animation and timing under the same lock as widget content."""

    def __init__(self, *, show_marker: bool, show_elapsed: bool) -> None:
        self._lock = RLock()
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._state = StatusState.RUNNING
        self._show_marker = show_marker
        self._standalone_animation_step = 0

    @property
    def state(self) -> StatusState:
        with self._lock:
            return self._state

    def _marker_segment(
        self, style: Style, animation_step: Optional[int]
    ) -> Optional[Segment]:
        if not self._show_marker:
            return None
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

    def _require_running(self) -> None:
        if self._state is not StatusState.RUNNING:
            raise RuntimeError("finished widgets cannot be changed")

    def _finish(self, state: StatusState) -> None:
        with self._lock:
            self._require_running()
            self._state = state
            self._elapsed.stop()

    def finish_as_success(self) -> None:
        self._finish(StatusState.SUCCESS)

    def finish_as_failure(self) -> None:
        self._finish(StatusState.FAILURE)

    def finish_as_interrupted(self) -> None:
        self._finish(StatusState.INTERRUPTED)

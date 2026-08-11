# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from enum import Enum, auto

from ansi_footer.segment import Segment
from ansi_footer.style import Style


class StatusState(Enum):
    RUNNING = auto()
    SUCCESS = auto()
    FAILURE = auto()
    INTERRUPTED = auto()


class Stateful:
    def __init__(self, *, show_marker: bool = True) -> None:
        self.state = StatusState.RUNNING
        self._show_marker = show_marker
        self._standalone_animation_step = 0

    @property
    def is_running(self) -> bool:
        return self.state is StatusState.RUNNING

    def marker_segment(
        self,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> Segment | None:
        if not self._show_marker:
            return None

        step = (
            self._standalone_animation_step
            if animation_step is None
            else animation_step
        )
        segment = _marker_for(style, self.state, step)
        if self.is_running and animation_step is None:
            self._standalone_animation_step += 1
        return segment

    def require_running(self) -> None:
        if not self.is_running:
            raise RuntimeError("finished widgets cannot be changed")

    def finish_as_success(self) -> None:
        self.require_running()
        self.state = StatusState.SUCCESS

    def finish_as_failure(self) -> None:
        self.require_running()
        self.state = StatusState.FAILURE

    def finish_as_interrupted(self) -> None:
        self.require_running()
        self.state = StatusState.INTERRUPTED


def _marker_for(style: Style, state: StatusState, animation_step: int) -> Segment:
    if state is StatusState.RUNNING:
        return style.status.running[animation_step % len(style.status.running)]
    if state is StatusState.SUCCESS:
        return style.status.success
    if state is StatusState.FAILURE:
        return style.status.failure
    return style.status.interrupted

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from enum import Enum, auto

from ansi_footer.span import Span
from ansi_footer.style import Style


class StatusState(Enum):
    RUNNING = auto()
    SUCCESS = auto()
    FAILURE = auto()
    INTERRUPTED = auto()


class Stateful:
    def __init__(self) -> None:
        self.state = StatusState.RUNNING
        self._marker_index = 0

    @property
    def is_running(self) -> bool:
        return self.state is StatusState.RUNNING

    def marker_span(self, style: Style) -> Span:
        span = _marker_for(style, self.state, self._marker_index)
        if self.is_running:
            self._marker_index = (self._marker_index + 1) % len(style.status.running)
        return span

    def marker_width(self, style: Style) -> int:
        return style.status.width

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


def _marker_for(style: Style, state: StatusState, index: int) -> Span:
    if state is StatusState.RUNNING:
        return style.status.running[index % len(style.status.running)]
    if state is StatusState.SUCCESS:
        return style.status.success
    if state is StatusState.FAILURE:
        return style.status.failure
    return style.status.interrupted

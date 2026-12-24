# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""A replaceable message with an optional elapsed time."""

from threading import RLock
from typing import Optional

from ansi_footer.segment import content_segment, fit_line
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer


class Text:
    """Show one message that may change throughout the life of the footer.

    Pass plain text or a formatted `Segment`. The timer starts at construction.
    Set `show_elapsed=False` for a heading. A text row has no task state, so
    aggregate groups ignore it when deciding their outcome.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_elapsed: bool = True,
    ) -> None:
        self._content = content_segment(text)
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._elapsed.start()
        self._lock = RLock()

    def update(self, text: object, /) -> None:
        """Replace the message while keeping the original start time."""
        content = content_segment(text)
        with self._lock:
            self._content = content

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Return one row with space reserved for the optional timer."""
        with self._lock:
            content = self._content
            elapsed = self._elapsed.text()
        return [
            fit_line(content.render(), columns, suffix=elapsed, ellipsis=style.ellipsis)
        ]

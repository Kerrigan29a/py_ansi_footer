# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from typing import Optional, Protocol, TypeVar

from ansi_footer.style import Style


class Widget(Protocol):
    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]: ...


WidgetT = TypeVar("WidgetT", bound=Widget)

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from ansi_footer.segment import Segment
from ansi_footer.style import EtaStyle


def eta_segments(style: EtaStyle, value: str) -> list[Segment]:
    return [
        style.open,
        style.symbol,
        Segment(f" {value}"),
        style.close,
    ]

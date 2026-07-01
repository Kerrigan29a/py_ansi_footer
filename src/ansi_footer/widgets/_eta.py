# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from ansi_footer.span import Span, render_spans, spans_width
from ansi_footer.style import EtaStyle


def eta_spans(style: EtaStyle, value: str) -> list[Span]:
    return [
        style.open,
        style.symbol,
        Span(f" {value}", width=1 + len(value)),
        style.close,
    ]


def eta_text(style: EtaStyle, value: str) -> str:
    return render_spans(eta_spans(style, value))


def eta_width(style: EtaStyle, value: str) -> int:
    return spans_width(eta_spans(style, value))

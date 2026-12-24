# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Run the widget gallery, then the examples that combine several features."""

import adaptive_tree
import bouncing
import compact_tree
import custom_eta
import dynamic_pipeline
import estimators
import group
import group_all
import group_any
import linear_eta
import outcomes
import progress
import rate
import slot
import status
import subtotals
import text
import thread_pool
import unknown_total
import window_title
from _demo import parse_style_argument


def main() -> None:
    style = parse_style_argument(__doc__)
    for example in (
        text,
        status,
        progress,
        subtotals,
        slot,
        group,
        group_all,
        group_any,
        unknown_total,
        rate,
        estimators,
        custom_eta,
        linear_eta,
        outcomes,
        bouncing,
        compact_tree,
        adaptive_tree,
        dynamic_pipeline,
        thread_pool,
        window_title,
    ):
        print(f"\n{example.__name__}.py  {example.__doc__}")
        example.demo(style)


if __name__ == "__main__":
    main()

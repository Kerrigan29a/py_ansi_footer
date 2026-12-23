# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Run one short example for each built-in widget."""

import group
import group_all
import group_any
import progress
import slot
import status
import subtotals
import text
from _demo import parse_style_argument


def main() -> None:
    style = parse_style_argument(__doc__)
    for name, run in (
        ("Text", text.demo),
        ("Status", status.demo),
        ("Progress", progress.demo),
        ("Subtotals", subtotals.demo),
        ("Slot", slot.demo),
        ("Group", group.demo),
        ("GroupAll", group_all.demo),
        ("GroupAny", group_any.demo),
    ):
        print(f"\n{name}")
        run(style)


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare pending markers during a simulated local installation of Lean."""

from dataclasses import dataclass, replace
from time import monotonic
from typing import Optional

from ansi_footer import (
    ASCIIStyle,
    Footer,
    Group,
    Progress,
    Segment,
    Slot,
    Status,
    Style,
    auto_refresh,
)
from ansi_footer.segment import fit_line

from _demo import demo_parser, pause, select_style

MARKERS = {1: "○", 2: "·", 3: "•"}
DEFAULT_MARKER = 3


@dataclass(frozen=True)
class StaticRow:
    """Keep the marker in the same column before and after a task runs."""

    marker: Segment
    label: str
    duration: str = ""

    def view(
        self, columns: int, style: Style, *, animation_step: Optional[int] = None
    ) -> list[str]:
        text = f"{self.marker.render()} {self.label}"
        return [fit_line(text, columns, suffix=self.duration, ellipsis=style.ellipsis)]


def extract_files(slot: Slot) -> str:
    files = slot.set(
        Progress(
            label="Extract",
            total=None,
            unit="files",
            show_rate=True,
            show_elapsed=False,
        )
    )
    for count in range(400, 16012, 400):
        pause(0.1)
        files.update(count)
    files.update(16012)
    pause(0.3)
    return f"Extract {files.current} files"


def demo(style: Style, marker: int = DEFAULT_MARKER) -> None:
    symbol = "o" if isinstance(style, ASCIIStyle) else MARKERS[marker]
    pending = replace(style.tree.branch, text=symbol)
    steps: list[tuple[Slot, str, str]] = []

    def queue(parent: Group, label: str, result: str = "") -> Slot:
        slot = parent.add(Slot())
        slot.set(StaticRow(pending, label))
        steps.append((slot, label, result or label))
        return slot

    with Footer(style=style, clear_on_exit=False) as footer:
        root = footer.add(Group("Local demo", show_marker=False))
        queue(root, "Install manager")
        lean = root.add(
            Group("Lean 4.37.1    macOS x86_64", show_marker=False, show_elapsed=False)
        )
        queue(lean, "Read archive", "Read archive   667.8 MiB")
        queue(lean, "Check SHA-256", "Check SHA-256  Matches the lock")
        extract = queue(lean, "Extract")
        queue(lean, "Check files")
        queue(root, "Check lock")
        offline = queue(
            root, "Run offline    0/2    lean, lake", "Run offline    2/2    lean, lake"
        )
        queue(root, "Clean up")

        with auto_refresh(footer):
            pause(0.6)
            for slot, label, result in steps:
                started = monotonic()
                if slot is extract:
                    result = extract_files(slot)
                elif slot is offline:
                    separator = "-" if isinstance(style, ASCIIStyle) else "·"
                    check = slot.set(
                        Progress(
                            label=f"Run offline {separator} lean --version",
                            total=2,
                            show_eta=False,
                            show_elapsed=False,
                        )
                    )
                    pause(0.6)
                    check.update(1, label=f"Run offline {separator} lake --version")
                    pause(0.7)
                    check.advance()
                    check.finish_as_success()
                else:
                    slot.set(Status(label, show_elapsed=False))
                    pause(0.7)
                duration = f"{monotonic() - started:.2f} s"
                slot.set(StaticRow(style.status.success, result, duration))
        lean.finish_as_success()
        root.finish_as_success()


if __name__ == "__main__":
    parser = demo_parser(__doc__)
    parser.add_argument(
        "--marker",
        type=int,
        choices=MARKERS,
        default=DEFAULT_MARKER,
        help="1 = open circle, 2 = middle dot, 3 = bullet (default). ASCII always uses o.",
    )
    args = parser.parse_args()
    demo(select_style(args.style), args.marker)

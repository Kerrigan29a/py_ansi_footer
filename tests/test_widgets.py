# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import re
from typing import Any
from unicodedata import east_asian_width
from unittest import TestCase
from unittest.mock import patch

import ansi_footer
import ansi_footer.widgets as widgets
from ansi_footer.ansi import restore_window_title, save_window_title, window_title
from ansi_footer import (
    ASCIIStyle,
    DarkStyle,
    DEFAULT_STYLE,
    EtaStyle,
    LightStyle,
    ProgressStyle,
    Span,
    StatusStyle,
    Style,
    TreeStyle,
)
from ansi_footer.style import fg_8bit
from ansi_footer.widgets._elapsed import format_elapsed, format_eta
from ansi_footer.widgets import (
    Group,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    Progress,
    Status,
    StatusState,
    Text,
)

ASCII_PROGRESS = ProgressStyle(
    filled=Span("#"),
    head=Span(">"),
    empty=Span("-"),
    open=Span("["),
    close=Span("]"),
)
ASCII_STYLE = Style(progress=ASCII_PROGRESS)
BRAILLE_STYLE = Style(
    progress=ProgressStyle(
        filled=Span("⣿"),
        head=Span("⣿"),
        empty=Span("⣉"),
        open=Span("⢸"),
        close=Span("⡇"),
    )
)
RUNNING_MARKER = "⠋"
NEXT_RUNNING_MARKER = "⠙"
SUCCESS_MARKER = "✓"
FAILURE_MARKER = "✗"
INTERRUPTED_MARKER = "!"
ANSI_RE = re.compile(r"\033\[[0-?]*[ -/]*[@-~]")


def visible_columns(text: str) -> int:
    return len(ANSI_RE.sub("", text))


class SpyWidget:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.columns: list[int] = []

    def view(self, columns: int, style: Style) -> list[str]:
        self.columns.append(columns)
        return self.lines


class EtaSpyWidget(SpyWidget):
    def __init__(
        self,
        lines: list[str],
        eta_seconds: float | None,
        *,
        state: StatusState = StatusState.RUNNING,
    ) -> None:
        super().__init__(lines)
        self._eta_seconds = eta_seconds
        self._state = state

    @property
    def state(self) -> StatusState:
        return self._state

    def set_state(self, state: StatusState) -> None:
        self._state = state

    def eta_seconds(self) -> float | None:
        return self._eta_seconds


class IncidentalStateWidget(SpyWidget):
    state = "done"


class ExternalStatefulWidget(SpyWidget):
    def __init__(self, lines: list[str], state: StatusState) -> None:
        super().__init__(lines)
        self.state = state


class NonCallableEtaWidget(SpyWidget):
    eta_seconds = 3.0


class InvalidEtaWidget(SpyWidget):
    state = StatusState.RUNNING

    def eta_seconds(self) -> object:
        return "soon"


class TextTests(TestCase):
    def test_update_replaces_text(self) -> None:
        text = Text("Starting", show_elapsed=False)

        text.update("Ready")

        self.assertEqual(text.view(80, DEFAULT_STYLE), ["Ready"])

    def test_view_uses_ellipsis_when_text_exceeds_columns(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["Star…"])

    def test_view_uses_ellipsis_when_only_one_column_is_available(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(1, DEFAULT_STYLE), ["…"])

    def test_width_allows_text_with_ansi_sequences_to_fit(self) -> None:
        text = Text("\033[1mReady\033[0m", width=5, show_elapsed=False)

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["\033[1mReady\033[0m"])

    def test_update_accepts_visible_width(self) -> None:
        text = Text("Starting", show_elapsed=False)

        text.update("\033[32mReady\033[0m", width=5)

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["\033[32mReady\033[0m"])

    def test_span_text_keeps_format_when_truncated(self) -> None:
        text = Text(
            Span("Ready", prefix="\033[1m", suffix="\033[0m"), show_elapsed=False
        )

        self.assertEqual(text.view(3, DEFAULT_STYLE), ["\033[1mRe\033[0m…"])

    def test_width_must_be_non_negative(self) -> None:
        with self.assertRaises(ValueError):
            Text("Ready", width=-1, show_elapsed=False)

    def test_width_must_be_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "5"]

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    Text("Ready", width=width, show_elapsed=False)

    def test_update_width_must_be_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "5"]
        text = Text("Ready", show_elapsed=False)

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    text.update("Ready", width=width)

    def test_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            text = Text("Ready")

            self.assertEqual(text.view(20, DEFAULT_STYLE), ["Ready       00:00:05"])

    def test_elapsed_can_be_hidden(self) -> None:
        text = Text("Ready", show_elapsed=False)

        self.assertEqual(text.view(20, DEFAULT_STYLE), ["Ready"])

    def test_elapsed_uses_days_when_needed(self) -> None:
        self.assertEqual(format_elapsed(0), "00:00:00")
        self.assertEqual(format_elapsed(3661), "01:01:01")
        self.assertEqual(format_elapsed(86_400), "1d 00:00:00")
        self.assertEqual(format_elapsed(183_845), "2d 03:04:05")

    def test_eta_uses_short_duration_format_when_needed(self) -> None:
        self.assertEqual(format_eta(None), "--:--:--")
        self.assertEqual(format_eta(0), "00:00:00")
        self.assertEqual(format_eta(0.04), "00:00:01")
        self.assertEqual(format_eta(0.8), "00:00:01")
        self.assertEqual(format_eta(1.2), "00:00:02")
        self.assertEqual(format_eta(12.2), "00:00:13")
        self.assertEqual(format_eta(75.1), "00:01:16")
        self.assertEqual(format_eta(3661.2), "01:01:02")
        self.assertEqual(format_eta(90_061.2), "1d 01:01:02")


class StyleTests(TestCase):
    def test_root_namespace_reexports_public_api_only(self) -> None:
        self.assertEqual(
            set(ansi_footer.__all__),
            {
                "ASCIIStyle",
                "DarkStyle",
                "DEFAULT_STYLE",
                "Footer",
                "EtaStyle",
                "Group",
                "GroupAll",
                "GroupAny",
                "GroupEtaMode",
                "LightStyle",
                "has_dark_background",
                "Progress",
                "ProgressStyle",
                "Status",
                "StatusState",
                "StatusStyle",
                "Span",
                "Style",
                "Text",
                "TreeStyle",
            },
        )
        self.assertNotIn("_validation", ansi_footer.__all__)
        self.assertNotIn("_content_span", ansi_footer.__all__)
        for name in ansi_footer.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(ansi_footer, name))

    def test_widgets_namespace_reexports_widget_api_only(self) -> None:
        self.assertEqual(
            set(widgets.__all__),
            {
                "Group",
                "GroupAll",
                "GroupAny",
                "GroupEtaMode",
                "Progress",
                "Status",
                "StatusState",
                "Text",
            },
        )
        self.assertNotIn("Span", widgets.__all__)
        self.assertNotIn("Style", widgets.__all__)
        self.assertNotIn("ProgressStyle", widgets.__all__)
        for name in widgets.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(widgets, name))

    def test_span_wraps_text(self) -> None:
        span = Span("Ready", prefix="<", suffix=">")

        self.assertEqual(span.render(), "<Ready>")

    def test_plain_span_is_identity(self) -> None:
        self.assertEqual(Span("Ready").render(), "Ready")

    def test_span_visible_width_uses_explicit_width_or_text_length(self) -> None:
        self.assertEqual(Span("Ready").visible_width(), 5)
        self.assertEqual(Span("Ready", width=3).visible_width(), 3)

    def test_span_width_must_be_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "5"]

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    Span("Ready", width=width)

    def test_span_width_must_be_non_negative(self) -> None:
        with self.assertRaises(ValueError):
            Span("Ready", width=-1)

    def test_status_style_width_must_be_positive_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "1"]

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    StatusStyle(
                        running=(Span("~"),),
                        success=Span("+"),
                        failure=Span("x"),
                        interrupted=Span("!"),
                        width=width,
                    )

        with self.assertRaises(ValueError):
            StatusStyle(
                running=(Span("~"),),
                success=Span("+"),
                failure=Span("x"),
                interrupted=Span("!"),
                width=0,
            )

    def test_status_style_allows_all_implicit_span_widths(self) -> None:
        style = StatusStyle(
            running=(Span("~"),),
            success=Span("+"),
            failure=Span("x"),
            interrupted=Span("!"),
            width=1,
        )

        self.assertEqual(style.width, 1)

    def test_status_style_allows_all_explicit_common_span_widths(self) -> None:
        style = StatusStyle(
            running=(Span("~", width=1),),
            success=Span("+", width=1),
            failure=Span("x", width=1),
            interrupted=Span("!", width=1),
            width=1,
        )

        self.assertEqual(style.width, 1)

    def test_status_style_rejects_mixed_implicit_and_explicit_span_widths(
        self,
    ) -> None:
        with self.assertRaises(ValueError):
            StatusStyle(
                running=(Span("~", width=1),),
                success=Span("+"),
                failure=Span("x"),
                interrupted=Span("!"),
                width=1,
            )

    def test_status_style_rejects_explicit_span_width_different_from_common_width(
        self,
    ) -> None:
        with self.assertRaises(ValueError):
            StatusStyle(
                running=(Span("~", width=2),),
                success=Span("+", width=2),
                failure=Span("x", width=2),
                interrupted=Span("!", width=2),
                width=1,
            )

    def test_tree_style_width_must_be_positive_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "2"]

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    TreeStyle(
                        branch=Span(". "),
                        last=Span(". "),
                        continuation=Span("  "),
                        indent=Span("  "),
                        width=width,
                    )

        with self.assertRaises(ValueError):
            TreeStyle(
                branch=Span(". "),
                last=Span(". "),
                continuation=Span("  "),
                indent=Span("  "),
                width=0,
            )

    def test_tree_style_allows_all_implicit_span_widths(self) -> None:
        style = TreeStyle(
            branch=Span(". "),
            last=Span(". "),
            continuation=Span("  "),
            indent=Span("  "),
            width=2,
        )

        self.assertEqual(style.width, 2)

    def test_tree_style_allows_all_explicit_common_span_widths(self) -> None:
        style = TreeStyle(
            branch=Span(". ", width=2),
            last=Span(". ", width=2),
            continuation=Span("  ", width=2),
            indent=Span("  ", width=2),
            width=2,
        )

        self.assertEqual(style.width, 2)

    def test_tree_style_rejects_mixed_implicit_and_explicit_span_widths(
        self,
    ) -> None:
        with self.assertRaises(ValueError):
            TreeStyle(
                branch=Span(". ", width=2),
                last=Span(". "),
                continuation=Span("  "),
                indent=Span("  "),
                width=2,
            )

    def test_tree_style_rejects_explicit_span_width_different_from_common_width(
        self,
    ) -> None:
        with self.assertRaises(ValueError):
            TreeStyle(
                branch=Span(". ", width=1),
                last=Span(". ", width=1),
                continuation=Span("  ", width=1),
                indent=Span("  ", width=1),
                width=2,
            )

    def test_progress_style_accepts_one_cell_bar_tokens(self) -> None:
        style = ProgressStyle(
            filled=Span("#"),
            head=Span(">"),
            empty=Span("-"),
            open=Span("["),
            close=Span("]"),
        )

        self.assertEqual(style.filled.visible_width(), 1)

    def test_progress_style_accepts_empty_delimiters(self) -> None:
        style = ProgressStyle(
            filled=Span("#"),
            head=Span(">"),
            empty=Span("-"),
            open=Span(""),
            close=Span(""),
        )

        self.assertEqual(style.open.visible_width(), 0)

    def test_progress_style_rejects_non_one_cell_bar_tokens(self) -> None:
        invalid_styles = [
            {"filled": Span("##")},
            {"head": Span(">>")},
            {"empty": Span("--")},
        ]

        for override in invalid_styles:
            with self.subTest(override=override):
                kwargs = {
                    "filled": Span("#"),
                    "head": Span(">"),
                    "empty": Span("-"),
                    "open": Span("["),
                    "close": Span("]"),
                }
                kwargs.update(override)
                with self.assertRaises(ValueError):
                    ProgressStyle(**kwargs)

    def test_progress_style_rejects_delimiters_wider_than_one_cell(self) -> None:
        invalid_styles = [
            {"open": Span("[[")},
            {"close": Span("]]")},
        ]

        for override in invalid_styles:
            with self.subTest(override=override):
                kwargs = {
                    "filled": Span("#"),
                    "head": Span(">"),
                    "empty": Span("-"),
                    "open": Span("["),
                    "close": Span("]"),
                }
                kwargs.update(override)
                with self.assertRaises(ValueError):
                    ProgressStyle(**kwargs)

    def test_fg_8bit_code_must_be_integer(self) -> None:
        invalid_codes: list[Any] = [True, 1.5, "1"]

        for code in invalid_codes:
            with self.subTest(code=code):
                with self.assertRaises(TypeError):
                    fg_8bit(code)

    def test_ascii_style_uses_ascii_symbols(self) -> None:
        style = ASCIIStyle()
        spans = (
            style.progress.filled.text,
            style.progress.head.text,
            style.progress.empty.text,
            style.progress.open.text,
            style.progress.close.text,
            *(span.text for span in style.status.running),
            style.status.success.text,
            style.status.failure.text,
            style.status.interrupted.text,
            style.tree.branch.text,
            style.tree.last.text,
            style.tree.continuation.text,
            style.tree.indent.text,
            style.eta.symbol.text,
            style.eta.open.text,
            style.eta.close.text,
            style.ellipsis.text,
        )

        self.assertTrue(all(span.isascii() for span in spans))

    def test_ascii_style_renders_status_with_ascii_marker(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(status.view(80, ASCIIStyle()), ["| Starting"])

    def test_dark_style_formats_status_markers_for_dark_backgrounds(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(
            status.view(80, DarkStyle()), ["\033[38;5;32m⠋\033[0m Starting"]
        )

        status.finish_as_success()

        self.assertEqual(
            status.view(80, DarkStyle()), ["\033[38;5;34m✓\033[0m Starting"]
        )

    def test_light_style_formats_status_markers_for_light_backgrounds(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(
            status.view(80, LightStyle()), ["\033[38;5;25m⠋\033[0m Starting"]
        )

        status.finish_as_failure()

        self.assertEqual(
            status.view(80, LightStyle()), ["\033[38;5;124m✗\033[0m Starting"]
        )

    def test_dark_style_formats_tree_prefixes_and_empty_progress_cells(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        progress = group.add(Progress(show_elapsed=False, show_eta=False, total=10))

        progress.update(4)

        self.assertEqual(
            group.view(13, DarkStyle()),
            [
                "\033[38;5;32m⠋\033[0m Tasks",
                "\033[38;5;239m╰ \033[0m━╸\033[38;5;239m───\033[0m  4/10",
            ],
        )

    def test_light_style_formats_tree_prefixes_and_empty_progress_cells(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        progress = group.add(Progress(show_elapsed=False, show_eta=False, total=10))

        progress.update(4)

        self.assertEqual(
            group.view(13, LightStyle()),
            [
                "\033[38;5;25m⠋\033[0m Tasks",
                "\033[38;5;253m╰ \033[0m━╸\033[38;5;253m───\033[0m  4/10",
            ],
        )

    def test_dark_style_keeps_eta_unformatted(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10)
            progress.update(4)

            expected = "━╸\033[38;5;239m───\033[0m  4/10 (℮ 00:00:08) 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), DarkStyle()),
                [expected],
            )

    def test_dark_style_formats_ellipsis_without_changing_layout_width(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(5, DarkStyle()), ["Star\033[38;5;239m…\033[0m"])

    def test_dark_style_does_not_cut_formatted_status_marker(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(status.view(1, DarkStyle()), ["\033[38;5;239m…\033[0m"])

    def test_progress_style_formats_bar_spans(self) -> None:
        style = Style(
            progress=ASCII_PROGRESS.with_format(
                filled=("F", "f"),
                head=("H", "h"),
                empty=("E", "e"),
                open=("O", "o"),
                close=("C", "c"),
            )
        )
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(4)

        self.assertEqual(progress.view(13, style), ["O[oF#fH>hE---eC]c  4/10"])

    def test_tree_style_formats_prefixes_without_changing_visible_width(self) -> None:
        style = Style(
            tree=DEFAULT_STYLE.tree.with_format(
                branch=("\033[2m", "\033[0m"),
                last=("\033[2m", "\033[0m"),
            )
        )
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(
            group.view(80, style),
            [
                "⠋ Tasks",
                "\033[2m├ \033[0mTask 1",
                "\033[2m╰ \033[0mTask 2",
            ],
        )


class StatusTests(TestCase):
    def test_state_markers_have_explicit_widths(self) -> None:
        self.assertEqual(DEFAULT_STYLE.status.running[0].text, RUNNING_MARKER)
        self.assertEqual(DEFAULT_STYLE.status.width, 1)
        self.assertEqual(DEFAULT_STYLE.status.success.text, SUCCESS_MARKER)
        self.assertEqual(DEFAULT_STYLE.status.interrupted.text, INTERRUPTED_MARKER)

    def test_running_status_uses_running_marker(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertIs(status.state, StatusState.RUNNING)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Starting"])

    def test_running_status_marker_advances_on_each_view(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Starting"])
        self.assertEqual(
            status.view(80, DEFAULT_STYLE), [f"{NEXT_RUNNING_MARKER} Starting"]
        )

    def test_status_uses_supplied_style_markers(self) -> None:
        style = Style(
            status=StatusStyle(
                running=(Span("~"),),
                success=Span("+"),
                failure=Span("x"),
                interrupted=Span("!"),
                width=1,
            )
        )
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(status.view(80, style), ["~ Starting"])

    def test_status_width_must_be_integer(self) -> None:
        invalid_widths: list[Any] = [True, 1.5, "5"]

        for width in invalid_widths:
            with self.subTest(width=width):
                with self.assertRaises(TypeError):
                    Status("Starting", width=width, show_elapsed=False)

    def test_update_replaces_status_text(self) -> None:
        status = Status("Starting", show_elapsed=False)

        status.update("Ready")

        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Ready"])

    def test_finish_as_success_uses_success_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_success()

        self.assertIs(status.state, StatusState.SUCCESS)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Running"])

    def test_finish_as_failure_uses_failure_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_failure()

        self.assertIs(status.state, StatusState.FAILURE)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{FAILURE_MARKER} Running"])

    def test_finish_as_interrupted_uses_interrupted_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_interrupted()

        self.assertIs(status.state, StatusState.INTERRUPTED)
        self.assertEqual(
            status.view(80, DEFAULT_STYLE), [f"{INTERRUPTED_MARKER} Running"]
        )

    def test_finish_as_method_after_finish_raises_runtime_error(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_success()

        with self.assertRaises(RuntimeError):
            status.finish_as_interrupted()
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Running"])

    def test_update_after_finish_raises_runtime_error(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_failure()

        with self.assertRaises(RuntimeError):
            status.update("Ready")
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{FAILURE_MARKER} Running"])

    def test_view_uses_ellipsis_when_status_exceeds_columns(self) -> None:
        status = Status("Running", show_elapsed=False)

        self.assertEqual(status.view(5, DEFAULT_STYLE), [f"{RUNNING_MARKER} Ru…"])

    def test_width_excludes_status_marker(self) -> None:
        status = Status("\033[1mReady\033[0m", width=5, show_elapsed=False)

        expected = f"{RUNNING_MARKER} \033[1mReady\033[0m"
        self.assertEqual(status.view(7, DEFAULT_STYLE), [expected])

    def test_finish_freezes_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 10]):
            status = Status("Running")
            status.finish_as_success()

            self.assertEqual(
                status.view(30, DEFAULT_STYLE),
                [f"{SUCCESS_MARKER} Running             00:00:05"],
            )


class AnsiTests(TestCase):
    def test_control_removes_escape_and_bell_characters(self) -> None:
        self.assertEqual(window_title("A\033B\007C"), "\033]2;ABC\007")

    def test_title_stack_sequences_use_xterm_window_title_controls(self) -> None:
        self.assertEqual(save_window_title(), "\033[22;2t")
        self.assertEqual(restore_window_title(), "\033[23;2t")


class GroupTests(TestCase):
    def test_empty_group_renders_status_line(self) -> None:
        group = Group("Tasks", show_elapsed=False)

        self.assertEqual(group.view(80, DEFAULT_STYLE), ["⠋ Tasks"])

    def test_group_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            group = Group("Tasks")

            self.assertEqual(group.view(20, DEFAULT_STYLE), ["⠋ Tasks     00:00:05"])

    def test_add_returns_widget(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        widget = Text("Task", show_elapsed=False)

        result = group.add(widget)

        self.assertIs(result, widget)

    def test_group_renders_children_with_tree_prefixes(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            [
                "⠋ Tasks",
                "├ Task 1",
                "╰ Task 2",
            ],
        )

    def test_group_uses_supplied_style_tree_prefixes(self) -> None:
        style = Style(
            tree=TreeStyle(
                branch=Span("+ "),
                last=Span("\\ "),
                continuation=Span("| "),
                indent=Span("  "),
                width=2,
            )
        )
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(group.view(80, style), ["⠋ Tasks", "+ Task 1", "\\ Task 2"])

    def test_group_renders_multiline_children_with_continuation_prefixes(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(SpyWidget(["One", "Two"]))
        group.add(SpyWidget(["Three", "Four"]))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            [
                "⠋ Tasks",
                "├ One",
                "│ Two",
                "╰ Three",
                "  Four",
            ],
        )

    def test_group_passes_remaining_columns_to_children(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        widget = group.add(SpyWidget(["Task"]))

        group.view(20, DEFAULT_STYLE)

        self.assertEqual(widget.columns, [18])

    def test_group_state_updates_status_line(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        child = group.add(Status("Task", show_elapsed=False))

        group.update("Done")
        child.finish_as_success()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{SUCCESS_MARKER} Done")

    def test_group_update_after_finish_raises_runtime_error(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_failure()
        group.finish_as_all_success()

        with self.assertRaises(RuntimeError):
            group.update("Done")

    def test_group_finish_after_finish_raises_runtime_error(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_failure()
        group.finish_as_all_success()

        with self.assertRaises(RuntimeError):
            group.finish_as_all_success()

    def test_group_add_after_finish_raises_runtime_error(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_failure()
        group.finish_as_all_success()

        with self.assertRaises(RuntimeError):
            group.add(Text("Task", show_elapsed=False))

    def test_group_exposes_state(self) -> None:
        group = Group("Tasks", show_elapsed=False)

        self.assertIs(group.state, StatusState.RUNNING)

    def test_group_all_success_finishes_success_when_all_stateful_children_succeed(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(
            Progress(show_elapsed=False, show_eta=False, label="Task 2", total=10)
        )

        first.finish_as_success()
        second.finish_as_success()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{SUCCESS_MARKER} Tasks")

    def test_group_all_success_finishes_failure_when_any_stateful_child_fails(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_success()
        second.finish_as_failure()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.FAILURE)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{FAILURE_MARKER} Tasks")

    def test_group_all_success_finishes_interrupted_when_child_is_interrupted(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_success()
        second.finish_as_interrupted()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.INTERRUPTED)
        self.assertEqual(
            group.view(80, DEFAULT_STYLE)[0], f"{INTERRUPTED_MARKER} Tasks"
        )

    def test_group_any_success_finishes_success_when_any_stateful_child_succeeds(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_failure()
        second.finish_as_success()
        group.finish_as_any_success()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{SUCCESS_MARKER} Tasks")

    def test_group_any_success_finishes_failure_when_no_stateful_child_succeeds(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_failure()
        second.finish_as_interrupted()
        group.finish_as_any_success()

        self.assertIs(group.state, StatusState.FAILURE)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{FAILURE_MARKER} Tasks")

    def test_group_any_success_finishes_interrupted_when_only_interrupted_children(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_interrupted()
        second.finish_as_interrupted()
        group.finish_as_any_success()

        self.assertIs(group.state, StatusState.INTERRUPTED)
        self.assertEqual(
            group.view(80, DEFAULT_STYLE)[0], f"{INTERRUPTED_MARKER} Tasks"
        )

    def test_group_finish_from_children_ignores_stateless_widgets(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("Info", show_elapsed=False))
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_success()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_finish_from_children_ignores_incidental_state_attribute(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(IncidentalStateWidget(["Info"]))
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_success()
        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_finish_from_children_uses_structural_status_state(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(ExternalStatefulWidget(["External"], StatusState.SUCCESS))

        group.finish_as_all_success()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_finish_from_children_requires_a_stateful_child(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("Info", show_elapsed=False))

        with self.assertRaises(RuntimeError):
            group.finish_as_all_success()

    def test_group_finish_from_children_rejects_running_stateful_children(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        group.add(Status("Task", show_elapsed=False))

        with self.assertRaises(RuntimeError):
            group.finish_as_all_success()

        self.assertIs(group.state, StatusState.RUNNING)

    def test_group_all_requires_explicit_eta_mode(self) -> None:
        group_all: Any = GroupAll

        with self.assertRaises(TypeError):
            group_all("Tasks")

    def test_group_all_rejects_non_enum_eta_mode(self) -> None:
        eta_mode: Any = "parallel"

        with self.assertRaises(TypeError):
            GroupAll("Tasks", eta_mode=eta_mode)

    def test_group_all_parallel_eta_uses_slowest_child(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["Slow"], 10))
        group.add(EtaSpyWidget(["Fast"], 4))

        self.assertEqual(group.eta_seconds(), 10)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:10)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_uses_structural_eta_seconds(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["External"], 6))

        self.assertEqual(group.eta_seconds(), 6)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:06)"))
        self.assertEqual(len(line), 30)

    def test_group_all_none_eta_mode_omits_aggregate_eta(self) -> None:
        group = GroupAll("Tasks", eta_mode=GroupEtaMode.NONE, show_elapsed=False)
        group.add(EtaSpyWidget(["First"], 10))
        group.add(EtaSpyWidget(["Second"], 4))

        self.assertIsNone(group.eta_seconds())
        self.assertEqual(group.view(30, DEFAULT_STYLE)[0], "⠋ Tasks")

    def test_group_all_parallel_eta_ignores_unknown_child_eta(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["Known"], 10))
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertEqual(group.eta_seconds(), 10)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:10)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_ignores_finished_children(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["Done"], 99, state=StatusState.SUCCESS))
        group.add(EtaSpyWidget(["Running"], 4))

        self.assertEqual(group.eta_seconds(), 4)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:04)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_is_unknown_without_known_child_eta(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertIsNone(group.eta_seconds())
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ --:--:--)"))
        self.assertEqual(len(line), 30)

    def test_group_eta_renders_next_to_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL)
            group.add(EtaSpyWidget(["Known"], 10))

            line = group.view(45, DEFAULT_STYLE)[0]

        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:10) 00:00:05"))
        self.assertEqual(len(line), 45)

    def test_group_eta_remains_visible_after_finish(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 5]):
            group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL)
            child = group.add(EtaSpyWidget(["Known"], 10))

            group.view(45, DEFAULT_STYLE)
            child.set_state(StatusState.SUCCESS)

            group.finish()
            line = group.view(45, DEFAULT_STYLE)[0]

        self.assertTrue(line.startswith(f"{SUCCESS_MARKER} Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:10) 00:00:05"))
        self.assertEqual(len(line), 45)

    def test_group_eta_is_zero_when_no_stateful_children_are_running(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        )
        group.add(EtaSpyWidget(["Done"], 10, state=StatusState.SUCCESS))

        self.assertEqual(group.eta_seconds(), 0)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:00)"))
        self.assertEqual(len(line), 30)

    def test_group_all_finish_uses_all_success_policy(self) -> None:
        group = GroupAll("Tasks", eta_mode=GroupEtaMode.NONE, show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_success()
        second.finish_as_failure()
        group.finish()

        self.assertIs(group.state, StatusState.FAILURE)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{FAILURE_MARKER} Tasks")

    def test_group_all_exposes_only_finish_policy(self) -> None:
        group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL)

        self.assertFalse(hasattr(group, "finish_as_all_success"))
        self.assertFalse(hasattr(group, "finish_as_any_success"))

    def test_group_any_eta_uses_fastest_known_child(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        group.add(EtaSpyWidget(["Slow"], 10))
        group.add(EtaSpyWidget(["Fast"], 4))
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertEqual(group.eta_seconds(), 4)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:04)"))
        self.assertEqual(len(line), 30)

    def test_group_any_eta_ignores_finished_children(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        group.add(EtaSpyWidget(["Failed"], 1, state=StatusState.FAILURE))
        group.add(EtaSpyWidget(["Running"], 100))

        self.assertEqual(group.eta_seconds(), 100)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ 00:01:40)"))
        self.assertEqual(len(line), 30)

    def test_group_any_eta_is_unknown_without_known_eta_children(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        group.add(EtaSpyWidget(["Unknown"], None))
        group.add(Text("Info", show_elapsed=False))

        self.assertIsNone(group.eta_seconds())
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(℮ --:--:--)"))
        self.assertEqual(len(line), 30)

    def test_group_eta_ignores_non_callable_eta_seconds_attribute(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        group.add(NonCallableEtaWidget(["Info"]))

        self.assertIsNone(group.eta_seconds())

    def test_group_eta_rejects_invalid_eta_seconds_return_value(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        group.add(InvalidEtaWidget(["Info"]))

        with self.assertRaises(TypeError):
            group.eta_seconds()

    def test_group_any_finish_uses_any_success_policy(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_failure()
        second.finish_as_success()
        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)
        line = group.view(80, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith(f"{SUCCESS_MARKER} Tasks"))
        self.assertTrue(line.endswith("(℮ 00:00:00)"))

    def test_group_any_finish_rejects_running_children_even_after_success(
        self,
    ) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_success()

        with self.assertRaises(RuntimeError):
            group.finish()

        self.assertIs(group.state, StatusState.RUNNING)

    def test_group_any_exposes_only_finish_policy(self) -> None:
        group = GroupAny("Tasks")

        self.assertFalse(hasattr(group, "finish_as_all_success"))
        self.assertFalse(hasattr(group, "finish_as_any_success"))


class ProgressTests(TestCase):
    def test_eta_symbol_uses_one_cell_layout_width(self) -> None:
        self.assertEqual(DEFAULT_STYLE.eta.symbol.visible_width(), 1)
        self.assertEqual(east_asian_width(DEFAULT_STYLE.eta.symbol.text), "N")

    def test_progress_does_not_inherit_status_text_api(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        )

        self.assertNotIsInstance(progress, Status)
        self.assertFalse(hasattr(progress, "text"))

    def test_total_must_be_positive_integer(self) -> None:
        invalid_totals: list[Any] = [True, 1.5, "10"]

        for total in invalid_totals:
            with self.subTest(total=total):
                with self.assertRaises(TypeError):
                    Progress(show_elapsed=False, show_eta=False, total=total)

        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=0)

    def test_initial_current_must_be_in_range(self) -> None:
        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=10, current=-1)
        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=10, current=11)

    def test_integer_update_sets_absolute_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(30)

        self.assertEqual(progress.current, 30)
        expected = "⠋ Download [##>-------]  30/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_advance_increments_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(2)
        progress.advance(3)

        expected = "[##>--]  5/10"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_update_rejects_non_integer_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        current: Any = "2"

        with self.assertRaises(TypeError):
            progress.update(current)

    def test_update_rejects_bool_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(TypeError):
            progress.update(True)

    def test_update_rejects_progress_outside_total_range(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(ValueError):
            progress.update(-1)
        with self.assertRaises(ValueError):
            progress.update(11)
        self.assertEqual(progress.current, 0)

    def test_advance_rejects_non_integer_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        amount: Any = 1.5

        with self.assertRaises(TypeError):
            progress.advance(amount)

    def test_advance_rejects_bool_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(TypeError):
            progress.advance(False)

    def test_advance_rejects_negative_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(ValueError):
            progress.advance(-1)
        self.assertEqual(progress.current, 0)

    def test_advance_rejects_amount_that_would_exceed_total(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(9)

        with self.assertRaises(ValueError):
            progress.advance(2)
        self.assertEqual(progress.current, 9)

    def test_progress_uses_available_columns_when_width_is_not_fixed(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        )

        progress.update(50)

        self.assertEqual(
            progress.view(30, ASCII_STYLE), ["⠋ Download [####>----]  50/100"]
        )

    def test_label_span_allows_formatted_label_to_fit(self) -> None:
        label = Span("Download", prefix="\033[36m", suffix="\033[0m")
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label=label,
            total=100,
        )

        progress.update(50)

        self.assertEqual(
            progress.view(30, ASCII_STYLE),
            ["⠋ \033[36mDownload\033[0m [####>----]  50/100"],
        )

    def test_unit_span_allows_formatted_unit_to_fit(self) -> None:
        unit = Span("bytes", prefix="\033[2m", suffix="\033[0m")
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit=unit,
        )

        progress.update(7)

        expected = "[>---------]   7/100 \033[2mbytes\033[0m"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_clamps_output_to_columns(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        )

        progress.update(50)

        self.assertEqual(len(progress.view(12, ASCII_STYLE)[0]), 12)

    def test_progress_does_not_cut_formatted_style_spans(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=1_000_000,
        )

        progress.update(0)

        self.assertEqual(
            progress.view(10, DarkStyle()),
            ["\033[38;5;239m─\033[0m\033[38;5;239m…\033[0m"],
        )

    def test_finish_as_success_updates_label_without_changing_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_success()

        self.assertEqual(progress.current, 50)
        expected = f"{SUCCESS_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_finish_as_failure_updates_label_without_completing_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_finish_as_interrupted_updates_label_without_completing_progress(
        self,
    ) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_interrupted()

        self.assertEqual(progress.current, 50)
        expected = f"{INTERRUPTED_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_finish_as_method_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.finish_as_interrupted()
        expected = f"{FAILURE_MARKER} Download [----------]   0/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_update_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.update(75)
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_advance_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.advance(10)
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_success_after_failure_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.finish_as_success()
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_suffix_uses_stable_widths(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(7)

        expected = "[>]   7/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_can_show_percentage(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            show_percent=True,
        )

        progress.update(7)

        expected = "[>]   7/100   7%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_percentage_does_not_show_100_before_total(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=200,
            show_percent=True,
        )

        progress.update(199)

        expected = "[#########>] 199/200  99%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_percentage_shows_100_at_total(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=200,
            show_percent=True,
        )

        progress.update(200)

        expected = "[##########] 200/200 100%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_can_show_unit_after_ratio(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit="bytes",
        )

        progress.update(7)

        expected = "[>---------]   7/100 bytes"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_can_show_unit_before_percentage(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit="files",
            show_percent=True,
        )

        progress.update(7)

        expected = "[>]   7/100 files   7%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(show_eta=False, total=10)
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE), [expected]
            )

    def test_progress_finish_freezes_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 10]):
            progress = Progress(show_eta=False, label="Task", total=10)
            progress.update(4)
            progress.finish_as_failure()

            expected = f"{FAILURE_MARKER} Task [#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_progress_eta_remains_visible_after_finish(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(label="Task", total=10)
            progress.update(4)
            progress.finish_as_failure()

            expected = f"{FAILURE_MARKER} Task [#>---]  4/10 (℮ 00:00:08) 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_progress_eta_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10)
            progress.update(4)

            expected = "[#>---]  4/10 (℮ 00:00:08) 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_progress_uses_supplied_style_eta_symbol(self) -> None:
        style = Style(
            progress=ASCII_PROGRESS,
            eta=EtaStyle(
                open=Span("("),
                symbol=Span("e"),
                close=Span(")"),
            ),
        )
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10)
            progress.update(4)

            expected = "[#>---]  4/10 (e 00:00:08) 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), style),
                [expected],
            )

    def test_progress_exposes_eta_seconds(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10)
            progress.update(4)

            self.assertEqual(progress.eta_seconds(), 7.5)

    def test_progress_eta_can_be_hidden(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(show_eta=False, total=10)
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE), [expected]
            )

    def test_progress_eta_is_unknown_before_first_advance(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10)

            expected = "[-----]  0/10 (℮ --:--:--) 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_default_progress_style_uses_rail(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(4)

        expected = "━╸───  4/10"
        self.assertEqual(
            progress.view(visible_columns(expected), DEFAULT_STYLE), [expected]
        )

    def test_progress_accepts_custom_style(self) -> None:
        style = Style(
            progress=ProgressStyle(
                filled=Span("■"),
                head=Span("▶"),
                empty=Span("□"),
                open=Span("{"),
                close=Span("}"),
            )
        )
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(5)

        self.assertEqual(progress.view(13, style), ["{■■▶□□}  5/10"])

    def test_head_is_the_last_filled_cell(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(1)
        expected = "[>---------]   1/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(40)
        expected = "[###>------]  40/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(41)
        expected = "[####>-----]  41/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(49)
        expected = "[####>-----]  49/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_braille_style_uses_braille_frame_and_empty_cells(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(5)

        expected = "⢸⣿⣿⣿⣉⣉⡇  5/10"
        self.assertEqual(
            progress.view(visible_columns(expected), BRAILLE_STYLE), [expected]
        )

    def test_limit_style_uses_full_bar_at_total(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(100)

        expected = "[##########] 100/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

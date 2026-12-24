# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check temporary titles both alone and around a display."""

import os
import sys
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import Footer, PresentationError, Text, window_title

SAVE = "\033[22;2t"
RESTORE = "\033[23;2t"


class Terminal(StringIO):
    def isatty(self) -> bool:
        return True


class WindowTitleTests(TestCase):
    def setUp(self) -> None:
        term = patch.dict(os.environ, {"TERM": "xterm"})
        term.start()
        self.addCleanup(term.stop)
        self.stream = Terminal()

    def test_title_uses_current_stdout_and_restores_once(self) -> None:
        with patch.object(sys, "stdout", self.stream):
            with window_title("Index") as set_title:
                self.assertEqual(self.stream.getvalue(), SAVE + "\033]2;Index\007")
                set_title("Files · 3/7")
            with self.assertRaises(RuntimeError):
                set_title("Too late")
        self.assertEqual(
            self.stream.getvalue(),
            SAVE + "\033]2;Index\007\033]2;Files · 3/7\007" + RESTORE,
        )

    def test_nested_blocks_use_the_terminal_stack(self) -> None:
        with window_title("Outer", stream=self.stream):
            with window_title("Inner", stream=self.stream):
                pass
        self.assertEqual(
            self.stream.getvalue(),
            SAVE + "\033]2;Outer\007" + SAVE + "\033]2;Inner\007" + RESTORE * 2,
        )

    def test_explicit_exit_text_needs_no_stack_and_survives_ctrl_c(self) -> None:
        with self.assertRaises(KeyboardInterrupt):
            with window_title("Run", restore="Shell", stream=self.stream):
                raise KeyboardInterrupt
        self.assertEqual(self.stream.getvalue(), "\033]2;Run\007\033]2;Shell\007")

    def test_payload_cannot_insert_commands_or_newlines(self) -> None:
        with window_title(
            "A\033B\007C", restore="\nDone\r", stream=self.stream
        ) as set_title:
            set_title("1\x9c2\x00\x7f\x9b3")
        self.assertEqual(
            self.stream.getvalue(), "\033]2;ABC\007\033]2;123\007\033]2;Done\007"
        )

    def test_redirected_and_dumb_terminals_stay_silent(self) -> None:
        for term, stream in (("xterm", StringIO()), ("dumb", Terminal())):
            with patch.dict(os.environ, {"TERM": term}):
                with window_title("One", stream=stream) as set_title:
                    set_title("Two")
                self.assertEqual(stream.getvalue(), "")

    def test_positive_short_writes_complete_all_commands(self) -> None:
        class Short(Terminal):
            def write(self, text: str) -> int:
                return super().write(text[:2])

        stream = Short()
        with window_title("Build", stream=stream) as set_title:
            set_title("Test")
        self.assertEqual(
            stream.getvalue(), SAVE + "\033]2;Build\007\033]2;Test\007" + RESTORE
        )

    def test_failed_save_does_not_pop_an_outer_title(self) -> None:
        with patch.object(self.stream, "write", return_value=0) as write:
            with self.assertRaisesRegex(
                PresentationError, "invalid terminal write count"
            ):
                with window_title("Build", stream=self.stream):
                    self.fail("entered after a failed save")
        write.assert_called_once_with(SAVE)

    def test_failed_initial_write_or_flush_restores_before_propagating(self) -> None:
        for operation in ("write", "flush"):
            stream = Terminal()
            write = stream.write

            def fail(text: str) -> int:
                if text == "\033]2;Build\007":
                    raise OSError("title failed")
                return write(text)

            fault = fail if operation == "write" else [OSError("title failed"), None]
            with (
                self.subTest(operation=operation),
                patch.object(stream, operation, side_effect=fault),
                self.assertRaisesRegex(PresentationError, "title failed"),
                window_title("Build", stream=stream),
            ):
                self.fail("entered after failed setup")
            self.assertTrue(stream.getvalue().endswith(RESTORE))

    def test_restore_failure_preserves_work_error(self) -> None:
        body = RuntimeError("work failed")
        with (
            patch.object(
                self.stream, "flush", side_effect=[None, OSError("restore failed")]
            ),
            self.assertRaises(RuntimeError) as caught,
            window_title("Work", stream=self.stream),
        ):
            raise body
        self.assertIs(caught.exception, body)
        self.assertIn("restore failed", getattr(body, "__notes__")[-1])
        self.assertEqual(self.stream.getvalue().count(RESTORE), 1)

    def test_footer_cleanup_and_title_restoration_are_independent(self) -> None:
        with window_title("Run", stream=self.stream) as set_title:
            with Footer(stream=self.stream, clear_on_exit=False) as footer:
                footer.add(Text("Done", show_elapsed=False))
            set_title("Finished")
        self.assertEqual(
            self.stream.getvalue(),
            SAVE + "\033]2;Run\007\nDone\n\033]2;Finished\007" + RESTORE,
        )

    def test_failed_final_view_still_restores_the_title(self) -> None:
        footer = Footer(stream=self.stream, clear_on_exit=False)
        with (
            patch.object(footer, "_write_final_output", side_effect=ValueError("view")),
            self.assertRaisesRegex(ValueError, "view"),
            window_title("Run", stream=self.stream),
            footer,
        ):
            pass
        self.assertTrue(self.stream.getvalue().endswith(RESTORE))

    def test_ambiguous_restore_failure_is_reported_without_popping_twice(self) -> None:
        def fail_after_write(text: str) -> int:
            count = write(text)
            if text == RESTORE:
                raise OSError("unknown result")
            return count

        write = self.stream.write
        with (
            patch.object(self.stream, "write", side_effect=fail_after_write),
            self.assertRaisesRegex(PresentationError, "unknown result"),
            window_title("Run", stream=self.stream),
        ):
            pass
        self.assertEqual(self.stream.getvalue().count(RESTORE), 1)

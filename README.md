# ansi-footer

`ansi-footer` provides small ANSI terminal status bars and progress widgets for
Python programs.

The project is not a curses UI framework. It should write plain ANSI escape
sequences to a text stream, keep normal `print()` output usable, and stay small
enough to understand in one pass.

## Scope

The first implementation target is a live footer controller plus progress
widgets:

- a `Footer` container that renders live widgets below normal output and can
  update terminal metadata such as the window title;
- conservative cursor anchoring so normal output continues above the live area
  without querying cursor position or reading from stdin;
- automatic live-area height calculation from widget content;
- current terminal width passed to widgets during rendering;
- a `Text` widget for live text;
- a `Status` widget for stateful live status text;
- a `Group` widget for visually nesting related live widgets under one
  stateful status line;
- progress bars with a known total;
- ANSI escape sequences only, without `curses` or similar terminal UI
  frameworks.

The design is inspired by the interaction model of these projects, not by a
source-compatible API:

- <https://github.com/Kerrigan29a/uiprogress>
- <https://github.com/Kerrigan29a/uilive>

## Python Support

`ansi-footer` requires Python 3.12 or newer. The tested support matrix is Python
3.12 through 3.14, including the free-threaded 3.14 build, matching the package
classifiers and CI/CD workflows.

## Current Status

The first implementation cut provides `Footer`, `Text`, `Status`, `Group`, and
determinate `Progress`.

```python
from ansi_footer import ASCIIStyle, Footer, Progress, Text

with Footer(clear_on_exit=False, style=ASCIIStyle()) as footer:
    status = Text("Starting")
    progress = Progress(label="Download", total=100)

    footer.add(status)
    footer.add(progress)

    for value in range(1, 101):
        status.update(f"Downloaded {value} bytes")
        progress.update(value)
        footer.set_title(f"Downloading {value}%")
        footer.render()

        print(f"Normal output: {value}")

    progress.finish_as_success()
```

The snippet above is intentionally minimal and is not duplicated as a file.
Runnable task examples:

- [examples/simple.py](examples/simple.py): sequential task simulation with
  failures and interrupted pending tasks;
- [examples/thread_pool.py](examples/thread_pool.py): concurrent task
  simulation where worker tasks update their own progress bars.

The root package is the preferred public import surface for `Footer`, built-in
widgets, styles, `Span`, terminal helpers, and widget state. The
`ansi_footer.widgets` namespace only reexports widget classes and widget state.

Task-oriented code should keep application work independent from concrete
widgets. The examples use neutral callbacks such as `on_progress()` and
`log(message)` inside task functions, then map task return values or exceptions
to widget states in a small `_run_task` adapter. Group-level coordination, such
as interrupting pending work or updating aggregate status, belongs in a separate
`_run_until_failure` function.

`Group` is visual nesting, not task orchestration. It has its own stateful status
line and renders child widgets with tree prefixes:

```python
from ansi_footer import Footer, Group, Progress

with Footer(clear_on_exit=False) as footer:
    group = footer.add(Group("Running tasks"))
    task1 = group.add(Progress(label="task1", total=10))
    task2 = group.add(Progress(label="task2", total=20))

    task1.advance()
    task2.advance(2)
    footer.render()
```

`Group.finish_as_all_success()` and `Group.finish_as_any_success()` can derive
the group state from finished stateful children. Stateless child widgets, such
as `Text`, are ignored. Running stateful children raise `RuntimeError` because
the group result is not decided yet. `Group` does not expose manual finish
methods; use one of these aggregate policies to close it.

Groups use a small structural contract for custom widgets. Any child whose
`state` attribute is a `StatusState` participates in group finish policy. Any
still-running stateful child with a callable `eta_seconds() -> float | None`
also participates in aggregate ETA. Children whose `state` is absent or not a
`StatusState` are treated as stateless footer-only widgets.

Use plain `Group` when the application chooses the aggregate policy at the call
site and does not need group-level ETA. Use `GroupAll` or `GroupAny` when the
group itself should carry a fixed aggregate result policy and, when meaningful,
ETA. `GroupAll` requires an explicit `GroupEtaMode`: use `GroupEtaMode.NONE`
when aggregate ETA would be misleading, such as serial execution, or
`GroupEtaMode.PARALLEL` when children run together and the group ETA should be
the slowest known ETA among still-running stateful children. `GroupAny` has no
ETA mode; it only has clear semantics for parallel alternatives after the
application has stopped losing alternatives and marked their widgets terminal,
usually as interrupted. `GroupAny.finish()` still requires every stateful child
to be terminal; it then succeeds if any child succeeded. While running, it uses
the fastest known ETA among still-running stateful children. Both expose
`finish()` instead of cross-policy finish methods. Children without ETA and
children that have already reached a terminal state are ignored by aggregate ETA
calculations. If no stateful children are still running, aggregate ETA is zero.
A group with running children but no known child ETA renders unknown ETA.
Aggregate group ETA is rendered in the same right-side timing block as elapsed
time.

`Footer` uses ANSI scrolling margins (`DECSTBM`) to reserve bottom terminal rows
while normal output scrolls above it. Microsoft documents this sequence for
Windows virtual terminal output, including status-bar use cases:
<https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences#scrolling-margins>.
On Windows, `Footer` tries to enable virtual terminal processing for the
selected output stream with `GetConsoleMode` and `SetConsoleMode`, using
explicit Win32 `ctypes` prototypes for the console API calls. If virtual
terminal processing cannot be enabled, rendering is disabled for that stream.

`Footer.render()` never queries cursor position and never reads from stdin.
When the footer is first anchored or changes height, it advances the terminal and
places the normal-output cursor on the last row above the footer. This avoids
leaving the cursor inside the footer, but it does not preserve the exact startup
cursor position.

When the output stream is not a TTY, such as stdout redirected to a file or
pipe, `Footer.render()`, `Footer.clear()`, and `Footer.set_title()` are
disabled. They do not emit ANSI control sequences or final footer output.
`Footer.columns` exposes the terminal width observed during the last
successful render. It is `0` until `render()` observes an interactive terminal,
and remains `0` when output is disabled because the stream is not a TTY.

If the widget output would leave fewer than two terminal rows for normal output,
`Footer` renders a one-line warning footer instead. If the terminal is too
short for two normal-output rows plus that warning, it hides the footer.

`Footer.set_title()` emits the ANSI OSC 2 sequence for the terminal window or
tab title. Before the first title change, `Footer` also tries the xterm
title-stack save sequence and tries the matching restore sequence on exit.
Terminals that do not implement that xterm extension can ignore it.

`Footer` owns visual style. Pass `style=Style(...)` to the footer to control
symbols used by all built-in widgets: status markers, progress bar cells, group
tree prefixes, ETA decoration, and ellipsis. Use `ASCIIStyle()` when the
terminal font does not render Unicode symbols reliably. Widgets keep task data
and state; they do not receive style directly.

`DarkStyle()` and `LightStyle()` keep the default Unicode symbols and add
xterm-256 foreground colors to state markers. Both presets use an 8-bit palette:
blue for running, green for success, red for failure, yellow for interruption,
and gray for secondary text. The secondary color is used for group tree
prefixes, pending progress bar cells, and ellipses. `Style()` stays
unformatted, and `ASCIIStyle()` stays uncolored and ASCII-only.

Use `has_dark_background(fallback=True, timeout=2)` when a program wants to
choose between `DarkStyle()` and `LightStyle()` at startup. It sends an OSC 11
terminal background-color query and briefly reads from terminal input. This is
an explicit opt-in probe, not part of `Footer` rendering. Call it before
creating `Footer`, before starting worker threads, and before any `input()`
prompt or other stdin reader can run. Do not call it while another thread or
prompt may read from stdin. If the terminal is not interactive, does not answer
before the timeout, or returns an unsupported response, the function returns
`fallback`.

```python
# Good: startup, before Footer, workers, or input prompts.
style = DarkStyle() if has_dark_background(fallback=True) else LightStyle()

# Bad: another stdin reader may consume the terminal response.
name = input("Name: ")
style = DarkStyle() if has_dark_background() else LightStyle()
```

The examples use `--style auto` by default. Their `main()` functions call
`has_dark_background()` explicitly and pick `DarkStyle()` or `LightStyle()`.
Pass `--style default` for uncolored Unicode, or `--style ascii` for ASCII-only
output.

Stateful widgets use an animated one-cell braille marker while running:
`⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧`. The marker becomes static when the widget finishes:
`✓` for success, `✗` for failure, and `!` for interruption.

`Progress` uses the progress spans embedded in the footer style. The default
`Style` uses `━` for completed cells, `╸` for the head, and `─` for pending
cells. `ASCIIStyle` uses ASCII-only progress spans without ANSI formatting.
Custom `Style` instances can supply a custom `ProgressStyle` with filled, head,
empty, open, and close spans. Progress output shows `current/total` by default;
`Progress.update(current)` requires `0 <= current <= total`, and
`Progress.advance(amount)` requires a non-negative amount that does not move the
current value beyond `total`. Out-of-range progress values raise `ValueError`
instead of being clamped. Pass `unit="bytes"` to append a unit after the ratio,
and `show_percent=True` to also show the whole completed percentage. Percentage
output only renders `100%` when `current == total`. Determinate progress bars
also show ETA by default; pass `show_eta=False` to hide it. ETA is estimated
from elapsed monotonic time, current progress, and remaining work. When a widget
finishes, elapsed time freezes and ETA keeps the last value derived from that
frozen elapsed time and current progress. Unknown estimates render as
`--:--:--`; known estimates use one-second granularity and the same format as
elapsed time: `HH:MM:SS` or `Nd HH:MM:SS`. The ETA block is controlled by
`EtaStyle` and is rendered in parentheses by default, such as `(℮ 00:00:08)`.

Built-in widgets show elapsed execution time by default. The timer is rendered
on the right as `HH:MM:SS`; after 24 hours it becomes `Nd HH:MM:SS`, for
example `2d 03:04:05`. `Text` keeps counting while it exists. Stateful widgets
such as `Status`, `Progress`, and `Group` freeze their elapsed timer when they
finish. Pass `show_elapsed=False` to hide the timer for any built-in widget.

Widget text, status text, progress labels, and progress units are treated as
trusted terminal content. The built-in widgets do not sanitize ANSI or other
control sequences, so callers can intentionally use terminal styling such as
color or bold text. Callers are responsible for keeping built-in widget content
compatible with the footer: newline, carriage return, cursor movement, BEL, and
similar control characters can break the one-widget-line layout.

`Text`, `Status`, `Group`, and `Progress` accept plain text for their caller
content. Plain text uses `len(text)` as its visible terminal width, which is
correct for unformatted single-cell text. Pass a `Span` instead when the content
includes ANSI styling, CJK characters, emoji, combining characters, or anything
else whose visible terminal width differs from Python string length.

```python
Progress(
    label=Span("Download", prefix="\033[1m", suffix="\033[0m"),
    total=100,
    unit=Span("bytes", prefix="\033[2m", suffix="\033[0m"),
)
```

`Span.width` is a layout hint, not a sanitizer or ANSI parser. Callers that use
advanced terminal content are responsible for keeping that content sensible if it
may be truncated. Built-in style ANSI is protected by `Span`-based fitting. For
plain caller strings with embedded ANSI, the library still cannot parse and
protect escape sequences; use `Span(prefix=..., suffix=...)` instead. `Text`,
`Status`, and `Group` also keep `width=` as a convenience for plain strings with
non-default visible width.

Style symbols are `Span` objects. A span stores the raw text, optional ANSI
prefix/suffix, and an optional visible width. `Span.width == 0` means "use the
span text length", or the container width when the container requires uniform
width. `StatusStyle.width` and `TreeStyle.width` are the source of truth for
their marker or prefix width. Their child spans must either all leave
`Span.width` at `0`, or all explicitly repeat the same container width. This
catches accidental mixed hardcoded widths without trying to infer real terminal
glyph width. `ProgressStyle.filled`, `head`, and `empty` must have visible width
`1`; `open` and `close` must have visible width `0` or `1`. These invariants are
validated when the style is built. Put ANSI color, bold, or dim sequences in
`Span` prefix and suffix instead of embedding them in span text.

`ProgressStyle.head` is always the last completed cell while progress is between
zero and total; partial cells count as completed. For example, 5/10 over 10
cells renders four `filled` cells, one `head` cell, and five `empty` cells.

`Status` and `Progress` decorate non-empty labels with the animated running
marker while running, `✓ Download` on success, `✗ Download` on failure, and
`! Download` on interruption. They expose explicit terminal methods:
`finish_as_success()`, `finish_as_failure()`, and `finish_as_interrupted()`.
Stateful widgets expose their current `StatusState` through the `state`
property. Progress state and value are separate: `finish_as_success()` marks
success but does not move `current`. The first finish call closes the widget
state. Later text updates, progress updates, advances, or finish calls raise
`RuntimeError`.

Use `with_format()` on `StatusStyle`, `ProgressStyle`, `TreeStyle`, or
`EtaStyle` to derive a formatted copy without changing raw span text or visible
width. `Style.ellipsis` is also a `Span`, so color presets can format
truncation markers without changing layout.

`Footer.finish()` only closes the terminal representation. It clears the live
area or writes the current widget output as normal terminal output when
`clear_on_exit=False`, then restores terminal metadata such as the window title.
It does not change widget state.
Widget updates happen directly on each widget, which lets worker threads update
their own progress bars while a main loop calls `Footer.render()`.

The built-in widgets guard their state with locks so `update()`, `advance()`,
and `view()` can be called from different threads. Normal `print()` output still
works without routing output through `Footer`, including in the examples. The
`Footer` object itself is a terminal writer, not a thread-safe scheduler: call
`render()`, `clear()`, `finish()`, and `set_title()` from one coordinator thread,
or guard those calls with the same application lock used around worker output.
The library does not serialize application `print()` calls. For strict ordering
between worker output and live rendering, callers can still add their own lock or
queue, but this is not required by the `ansi-footer` API. The full
[thread-pool example](examples/thread_pool.py) shows workers updating their own
progress bars while the main thread renders, and uses a shared lock to keep
worker prints and `Footer.render()` from interleaving.

## Expected Python Shape

The package uses the standard `src/` layout:

```text
src/
  ansi_footer/
```

The import package name is `ansi_footer`. The distribution name is
`ansi-footer`.

The core should keep terminal effects at the boundary. Widget update and view
logic should be testable as ordinary Python functions that return plain render
data or strings before the status-bar shell writes ANSI sequences.

## Installation

Use these commands when consuming a tagged release. This repository is private,
so the calling environment must already be authenticated for GitHub access.

Install a tagged release from Git over HTTPS:

```console
python -m pip install "ansi-footer @ git+https://github.com/Kerrigan29a/py_ansi_footer.git@vX.Y.Z"
```

For private GitHub repositories, SSH is often the least surprising Git-based
install because no token appears in project files:

```console
python -m pip install "ansi-footer @ git+ssh://git@github.com/Kerrigan29a/py_ansi_footer.git@vX.Y.Z"
```

In another project's `pyproject.toml`, that can be written as:

```toml
dependencies = [
    "ansi-footer @ git+ssh://git@github.com/Kerrigan29a/py_ansi_footer.git@vX.Y.Z",
]
```

For private release artifacts, download the wheel first with an authenticated
tool, then install the local file. A direct `pip install
https://github.com/.../releases/download/...` request does not normally reuse
Git or SSH credentials.

```console
gh release download vX.Y.Z \
  --repo Kerrigan29a/py_ansi_footer \
  --pattern "ansi_footer-X.Y.Z-py3-none-any.whl" \
  --dir /tmp/py_ansi_footer

python -m pip install /tmp/py_ansi_footer/ansi_footer-X.Y.Z-py3-none-any.whl
```

## Private Project Integration

When another private project needs an immediate `ansi-footer` change, keep a
development checkout inside that project, ignore it from the parent repository,
and install it editable into the parent project's virtual environment.

From project `A`:

```console
mkdir -p .dev
git clone git@github.com:Kerrigan29a/py_ansi_footer.git .dev/py_ansi_footer
printf ".dev/\n" >> .gitignore
python -m pip install -e .dev/py_ansi_footer
```

Then edit `.dev/py_ansi_footer` while working from project `A` in the same
editor or Codex session. The editable install makes changes available
immediately to project `A`.

Check which checkout is being imported:

```console
python -c "import ansi_footer; print(ansi_footer.__file__)"
```

Commit and push the library change from the nested checkout:

```console
git -C .dev/py_ansi_footer status
git -C .dev/py_ansi_footer add -A
git -C .dev/py_ansi_footer commit -m "fix: describe the ansi-footer change"
git -C .dev/py_ansi_footer push
```

Keep `.dev/py_ansi_footer` out of project `A`'s Git history. When the change is
stable, tag an `ansi-footer` release and move project `A` back to a tagged
dependency.

If you prefer not to clone the repository twice, use a Git worktree from the
main `py_ansi_footer` checkout:

```console
mkdir -p ~/Documents/project_A/.dev
git -C ~/Documents/py_ansi_footer worktree add \
  ~/Documents/project_A/.dev/py_ansi_footer \
  -b feature/ansi-footer-change \
  main

cd ~/Documents/project_A
python -m pip install -e .dev/py_ansi_footer
```

Use a separate branch for the worktree because Git cannot check out the same
branch in two worktrees at once.

## Development

Use this section when working directly in this repository checkout. Create a
virtual environment and install development dependencies:

```console
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Runtime dependencies live in `project.dependencies`. Development-only tools
live in the `dev` optional dependency group in `pyproject.toml`.

Run the repeatable checks:

```console
python -m ruff format --check src tests examples scripts
python -m ruff check src tests examples scripts
python -m ty check
python -m mypy
python -m unittest discover -s tests
```

Format and fix lintable issues:

```console
python -m ruff format src tests examples scripts
python -m ruff check --fix src tests examples scripts
```

Run examples from the editable install:

```console
python examples/simple.py --style ascii
python examples/thread_pool.py --style ascii
```

Build and verify distribution artifacts:

```console
python -m build
python -m twine check dist/*
```

After changing the package version, refresh editable metadata before checking
the installed distribution version:

```console
python -m pip install -e ".[dev]"
python scripts/check_release_version.py vX.Y.Z --check-installed
```

## Release

Before releasing, update `__version__` in
[src/ansi_footer/\_\_init\_\_.py](src/ansi_footer/__init__.py), run the checks,
validate that the intended tag matches the package version, commit the version
change, and create a semantic version tag:

```console
python scripts/check_release_version.py vX.Y.Z --check-installed
```

```console
git tag vX.Y.Z
git push origin main
git push origin vX.Y.Z
```

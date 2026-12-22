# ansi-footer

`ansi-footer` provides ANSI terminal footers for Python programs that still use
ordinary `print()` output.

The library is deliberately small. It is not a curses-style UI framework. A
`Footer` reserves a live area at the bottom of the terminal, widgets render into
that area, and normal output scrolls above it.

Use it when a script or CLI needs visible progress without taking ownership of
the whole terminal.

## Features

- Bottom live region managed with ANSI escape sequences.
- Ordinary `print()` output continues above the live region.
- Footer height is calculated from widget output.
- Widgets receive the current terminal width during rendering.
- Non-TTY output stays silent, so redirected stdout is not polluted with ANSI.
- Windows support uses public Win32 console APIs to enable virtual terminal
  processing when possible.
- Built-in widgets cover text, stateful status, determinate progress, and nested
  groups.
- Styles centralize status markers, progress cells, group tree prefixes, ETA
  decoration, ellipsis, colors, and text formatting.

## Requirements

`ansi-footer` requires Python 3.9 or newer.

The package uses `wcwidth` to measure Unicode terminal cells, parse ANSI
formatting sequences, and clip text without splitting grapheme clusters.

The CI/CD workflows test Python 3.9 through 3.15, including the free-threaded
builds of 3.14 and 3.15. Releases use the distributions built on standard
Python 3.15 after all jobs pass.

## Quick Start

```python
from ansi_footer import ASCIIStyle, Footer, Progress, Text

with Footer(clear_on_exit=False, style=ASCIIStyle()) as footer:
    status = footer.add(Text("Starting"))
    progress = footer.add(Progress(label="Download", total=100))

    for value in range(1, 101):
        status.update(f"Downloaded {value} bytes")
        progress.update(value)
        footer.set_title(f"Downloading {value}%")
        footer.render()

        print(f"Normal output: {value}")

    progress.finish_as_success()
```

Runnable examples:

- [examples/dynamic_pipeline.py](examples/dynamic_pipeline.py): sequentially
  replaces the widget in one stable footer position.
- [examples/simple.py](examples/simple.py): sequential task simulation.
- [examples/thread_pool.py](examples/thread_pool.py): worker tasks update their
  own progress bars while the main thread renders.

## Mental Model

`Footer` owns terminal effects:

- cursor movement;
- line clearing;
- scroll-region setup;
- terminal title updates;
- stream capability checks;
- style distribution.

Widgets own data and state. A widget implements
`view(columns, style, *, animation_step=None)` and returns zero or more strings
for the footer to draw. `Footer` supplies one unbounded animation step for the
complete render; container widgets must forward it to their children. Each
animated widget maps the step to its own frame sequence. Widget rendering can
be tested without a real terminal because the terminal boundary stays in
`Footer`.

Custom widgets written for the earlier two-argument protocol must accept the
new optional keyword. A widget that delegates rendering should forward it:

```python
def view(self, columns, style, *, animation_step=None):
    return self.child.view(
        columns,
        style,
        animation_step=animation_step,
    )
```

`Footer.finish()` only closes the terminal representation. It clears the live
area, or writes the current widget output as normal terminal output when
`clear_on_exit=False`. It does not change widget state.

Update widgets directly. This keeps application work independent from terminal
rendering and lets worker threads update their own widgets while a coordinator
thread calls `Footer.render()`.

## Public API

The root package is the preferred import surface:

```python
from ansi_footer import (
    Footer,
    Group,
    GroupAll,
    GroupAny,
    PresentationError,
    Progress,
    Slot,
    Status,
    Text,
)
from ansi_footer import ASCIIStyle, DarkStyle, LightStyle, Segment
```

`ansi_footer.widgets` only reexports widget classes and widget state or policy
types. It does not reexport styling primitives.

### Best-Effort Presentation

`PresentationError` identifies environmental terminal failures. An application
that treats progress as optional can catch it, disable further presentation,
and continue its primary work. Use an explicit Footer lifecycle so cleanup
failure can be handled independently:

```python
footer = Footer()
presentation_enabled = True

try:
    for item in items:
        process(item)
        progress.advance()

        if presentation_enabled:
            try:
                footer.render()
            except PresentationError:
                presentation_enabled = False
finally:
    try:
        footer.finish()
    except PresentationError:
        pass
```

Keep widget updates outside this handler. Invalid progress, finished-widget
updates, invalid arguments, and finished-footer operations remain
`ValueError` or `RuntimeError` because they indicate programming-contract
violations.

The caller-owned `presentation_enabled` flag records whether presentation
should still be attempted after a failure. It is deliberately different from
`Footer.supports_live_rendering`, which is the immutable capability detected
when the Footer was constructed.

`PresentationError` derives directly from `Exception`, not `OSError`. Code
written for earlier releases that catches footer-originated `OSError` should
catch `PresentationError` instead. The original `OSError`, `ValueError`, or
platform exception remains available as `error.__cause__`.

## Widgets

### Text

`Text` is the simplest widget. It shows live text and has no terminal state.

```python
status = footer.add(Text("Starting"))
status.update("Working")
```

`Text` keeps its elapsed timer running while it exists unless
`show_elapsed=False` is passed.

### Status

`Status` is stateful text. While running, it shows the running marker from the
footer style. It can finish in one of three terminal states:

```python
status.finish_as_success()
status.finish_as_failure()
status.finish_as_interrupted()
```

The first finish call closes the widget. Later updates or finish calls raise
`RuntimeError` instead of being ignored.

Pass `show_marker=False` to hide the complete marker region. The widget keeps
its state and elapsed time, and no blank marker cell or separator is reserved.
The same option applies to `Progress`, `Group`, `GroupAll`, and `GroupAny`.
For a group, it affects only the group status line; every child keeps its own
marker policy.

```python
status = footer.add(Status("Connecting", show_marker=False))
```

`Text` and `Status` are independent widget types. `Status` does not subclass
`Text` because their update lifecycle differs.

### Progress

`Progress` represents work with a known total.

```python
progress = footer.add(Progress(label="Download", total=100, unit="bytes"))
progress.update(25)
progress.advance()
progress.finish_as_success()
```

Rules:

- `total` must be positive.
- `Progress.update(current)` requires `0 <= current <= total`.
- `Progress.advance(amount)` requires a non-negative amount that does not move
  `current` beyond `total`.
- Out-of-range values raise `ValueError`; they are not clamped.
- `finish_as_success()` marks success but does not change `current`.
- `show_marker=True` by default.
- `show_percent=False` by default.
- `show_eta=True` by default.
- `show_elapsed=True` by default.

Progress output always shows `current/total`. The `current` value is padded to
the width of `total`, so ratios stay aligned. `unit` is rendered after the
ratio. If `show_percent=True`, the percentage only renders `100%` when
`current == total`.

ETA uses elapsed monotonic time, current progress, and remaining work. Unknown
ETA renders as `--:--:--`. Known ETA uses one-second granularity and the same
format as elapsed time: `HH:MM:SS` or `Nd HH:MM:SS`. The ETA block is controlled
by `EtaStyle` and renders in parentheses by default, for example
`(℮ 00:00:08)`.

Finishing a `Progress` stops its elapsed timer but does not change `current`.
Its terminal ETA therefore remains stable as the last estimate derived from its
terminal progress and elapsed time. A conventional success at `current ==
total` has ETA zero. An early success, failure, or interruption may retain a
nonzero ETA, which preserves useful context for later analysis.

### Slot

`Slot` keeps one stable visual position while its widget changes:

```python
from ansi_footer import Footer, Progress, Slot, Status

with Footer() as footer:
    operation = footer.add(Slot())

    scan = operation.set(Status("Scanning"))
    footer.render()
    scan.finish_as_success()

    copy = operation.set(Progress(label="Copying", total=10))
    copy.advance()
    footer.render()

    operation.clear()
    footer.render()
```

`Slot()` starts empty, so its `view()` returns no lines. `set(widget)` publishes
the widget and returns that exact object. `clear()` is idempotent. The
application keeps the returned object and remains responsible for updating and
finishing it.

`Slot` only delegates visual rendering. It does not expose or forward child
state, ETA, elapsed time, or lifecycle operations. A stateful widget inside a
slot therefore does not participate in a parent group's aggregate policy.

Slot membership is thread-safe. A render snapshots the current widget and calls
its `view()` without holding the slot lock. Consequently, `set()` or `clear()`
can complete while an older render is still running, and that render may finish
with the previous widget. Publishing membership does not wait for prior renders
to become quiescent.

A slot cannot contain itself directly. Indirect cycles between slots or other
composite widgets are unsupported.

### Group

`Group` visually nests widgets under a stateful status line:

```python
from ansi_footer import Footer, Group, Progress

with Footer(clear_on_exit=False) as footer:
    group = footer.add(Group("Running tasks", show_marker=False))
    task1 = group.add(Progress(label="task1", total=10))
    task2 = group.add(Progress(label="task2", total=20))

    task1.advance()
    task2.advance(2)
    footer.render()
```

Only the group header hides its marker here. Both progress children retain the
default `show_marker=True` policy.

`Group` is visual structure, not task orchestration. The application remains
responsible for starting, stopping, cancelling, and joining tasks.

Use:

- `Group` when the application chooses the aggregate finish policy at the call
  site.
- `GroupAll` when the group succeeds only if every stateful child succeeds.
- `GroupAny` when parallel alternatives race and the group succeeds if any
  stateful child succeeds.

Plain `Group` can finish explicitly with `finish_as_success()`,
`finish_as_failure()`, or `finish_as_interrupted()`. These methods do not inspect
or modify children. It can instead use `finish_as_all_success()` or
`finish_as_any_success()` to derive its result from finished stateful children.
`GroupAll.finish()` and `GroupAny.finish()` apply their fixed policy.

Group policy ignores stateless children such as `Text`. A child participates
when its `state` attribute is a `StatusState`. While a group is running, a
still-running stateful child with a callable `eta_seconds()` method can
contribute a number of seconds or return `None` if its estimate is unknown.

Groups assign tree prefixes after filtering children that return no lines.
Zero-line children do not leave empty branches or change which visible child
gets the final branch marker. This filtering is visual only: a direct zero-line
stateful child still participates in group state and ETA. A stateful widget
inside `Slot` does not, because the slot itself is stateless.

Running stateful children raise `RuntimeError` during group finish because the
result is not decided yet.

`GroupAll` requires an explicit `GroupEtaMode`:

- `GroupEtaMode.NONE`: aggregate ETA would be misleading.
- `GroupEtaMode.PARALLEL`: children run together, so group ETA is the slowest
  known ETA among still-running stateful children.

`GroupAny` has no ETA mode. It only has clear semantics for parallel
alternatives. While running, it uses the fastest known ETA among still-running
stateful children. The application should mark losing alternatives terminal,
usually as interrupted, before finishing the group.

When a group `finish()` call succeeds, ETA-enabled groups query each terminal
stateful child once and freeze the aggregate: `GroupAll(PARALLEL)` uses the
maximum known ETA and `GroupAny` uses the minimum. The result remains visible as
the last estimate available at termination; terminal state does not reset it.
If no terminal provider returns a known ETA, the group freezes `None`, so a
parent group can ignore the unavailable value. The finished group's own view
renders that unavailable snapshot as fallback `0` (`00:00:00`). This is a
display fallback, not a measured terminal estimate. `GroupEtaMode.NONE` never
queries child ETA providers.

A structural ETA provider used by an ETA-enabled group must remain callable
after its widget becomes terminal. It must return `None` or a stable, finite,
non-negative real number. Boolean and non-real values raise `TypeError`;
negative and non-finite values raise `ValueError`. A provider error leaves the
group running without publishing a final ETA snapshot.

Structural `state` and `eta_seconds()` observations must not mutate child
lifecycle state. If either observation re-enters a public operation on the same
group while `finish()` is in progress, that operation raises `RuntimeError`.
This includes mutation, rendering, ETA observation, and another finish call.
The read-only `state` property remains available.

## Terminal Behavior

`Footer` uses ANSI scrolling margins (`DECSTBM`) to reserve bottom terminal
rows. Microsoft documents this sequence for Windows virtual terminal output,
including status-bar use cases:
https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences#scrolling-margins.

On Windows, `Footer` tries to enable virtual terminal processing with
`GetConsoleMode` and `SetConsoleMode`. If the selected stream cannot support
ANSI virtual terminal output, rendering is disabled for that stream.

`Footer.render()` never queries cursor position and never reads from stdin. When
the footer is first anchored or changes height, it advances the terminal and
places the normal-output cursor on the last row above the footer. This keeps
ordinary output out of the live area, but it does not preserve the exact startup
cursor position.

`Footer` observes vertical resizing only when `render()` or `clear()` is called.
After an observed height change, it does not erase rows using the old footer's
coordinates. A render resets the scrolling margins, moves to the current
terminal bottom, and scrolls enough blank rows into place before drawing the new
footer. This preserves ordinary output by moving it toward terminal history,
but an old footer copy may remain visible there. A clear after resizing resets
the margins without erasing the uncertain old footprint.

A terminal that changes height and returns to its previous height between two
library calls is indistinguishable from a terminal that did not resize. The
library deliberately installs no resize listener and does not inspect terminal
screen contents.

Live rendering requires a complete positive terminal width and height. Footer
combines explicit `COLUMNS` and `LINES` values with dimensions reported by the
selected stream, but it does not replace missing dimensions with a guessed
80x24 screen. If complete geometry is unavailable before the first render,
`Footer.render()` emits nothing and does not invoke widget views.

If geometry becomes unavailable after a footer was drawn, Footer abandons that
footprint without addressing its uncertain rows. It preserves the cursor and
resets the scrolling margins, so an old footer copy may remain as ordinary
terminal history. A later render with complete geometry anchors a fresh footer.
Interrupted detachment remembers whether it must restore before restarting,
restore after a completed reset, or only retry a flush.

When the stream is not a TTY, `Footer.render()`, `Footer.clear()`, and
`Footer.set_title()` do nothing. They do not emit ANSI sequences or final footer
output.

`Footer.supports_live_rendering` exposes this live-output capability decision
immediately after construction. A false value is sufficient to skip
orchestration needed only for live progress. A true value only permits attempts:
it does not guarantee complete geometry, visible widget output, sufficient
terminal height, successful future I/O, or an unfinished Footer. The property
does not re-probe and remains unchanged after `PresentationError` or
`Footer.finish()`.

`Footer.columns` exposes the terminal width observed during the last successful
render. It is `0` before the first successful render and remains `0` when output
is disabled because the stream is not a TTY. A render skipped because geometry
is incomplete does not replace the last successful value.

If widget output would leave fewer than two terminal rows for normal output,
`Footer` renders a one-line warning footer. If the terminal is too short for two
normal-output rows plus that warning, it hides the footer.

`Footer.set_title()` emits ANSI OSC 2 for the terminal window or tab title.
Before the first title change, `Footer` also tries the xterm title-stack save
sequence and tries the matching restore sequence on exit. Terminals that do not
support that xterm extension can ignore it.

Terminal writers may report a positive short write. `Footer` continues from the
reported character offset until the complete output has been written. A write
or flush `OSError`, including an invalid write count, becomes
`PresentationError`. A `ValueError` from a closed external stream uses the same
boundary. The original exception is retained as `__cause__`.

Live redraw remains recoverable after an ambiguous write or flush failure. With
`clear_on_exit=False`, final widget output has a stricter replay boundary. Once
writing that normal-output snapshot starts, `Footer` never regenerates or
replays it after an exception because doing so could duplicate an unknown
prefix. `PresentationError` propagates, and the snapshot may remain truncated.
The Footer stays open until cleanup succeeds; a later `finish()` still clears
live output rendered in the meantime, retries a flush known to follow a
complete write, and restores the title.

Normal final output needs a formatting width but does not use terminal rows. If
complete geometry is unavailable, `clear_on_exit=False` uses a currently known
positive width, then the width from the last successful render, and finally 80
columns. The final fallback only formats normal text. It is never used for
footer fitting, cursor addressing, scrolling margins, clearing, or
`Footer.columns`.

A title restore whose complete write was confirmed is not sent again after
flush failure; only the flush is retried. If the restore write itself raises,
the sequence remains eligible for conservative retry because its external effect
is unknown. Before a later `set_title()` starts a fresh save/update cycle,
`Footer` completes either pending recovery. If recovery fails again, no new save
or update is emitted and the same obligation remains pending for the next call.
If an exception is already active and title restoration or context-manager
cleanup raises `PresentationError`, the active exception remains primary and
receives an exception note describing the cleanup failure. On Python 3.9 and
3.10, the note is available in `error.__notes__`. Python 3.11 and later also
show it in tracebacks. The existing cause and context remain unchanged.
Other cleanup failures retain normal Python precedence, so `KeyboardInterrupt`,
`SystemExit`, and programming errors are not suppressed.

## Threading And Output

Built-in widgets synchronize access to their own mutable state, so `update()`,
`advance()`, and `view()` may be called from different threads and each
`view()` observes a complete per-widget state snapshot. `Group.view()` snapshots
membership, then views group status and each listed child independently; it does
not provide one atomic snapshot across child widgets.

`animation_step` is an immutable, zero-based render counter and may be forwarded
explicitly across threads. There is no ambient thread-local or context-local
render state.

`Footer` is a terminal writer, not a scheduler. Call `render()`, `clear()`,
`finish()`, and `set_title()` from one coordinator thread, or guard those calls
with an application lock.

The library does not serialize application `print()` calls. The thread-pool
example uses a shared lock to keep worker prints and `Footer.render()` from
interleaving.

Task functions should not depend on concrete widgets when a callback is enough.
The examples pass neutral callbacks such as `on_progress()` and `log(message)`
into task functions, then map return values or exceptions to widget states in a
small adapter.

## Styles

`Footer` owns visual style. Pass `style=Style(...)` to the footer to control
symbols and formatting for all built-in widgets.

Built-in presets:

- `Style()`: Unicode symbols without ANSI formatting.
- `DEFAULT_STYLE`: default unformatted Unicode style instance.
- `ASCIIStyle()`: ASCII-only and uncolored.
- `DarkStyle()`: Unicode symbols with xterm-256 foreground colors for dark
  backgrounds.
- `LightStyle()`: Unicode symbols with xterm-256 foreground colors for light
  backgrounds.

The colored presets use blue for running, green for success, red for failure,
yellow for interruption, and gray for secondary text. Secondary text is used for
group tree prefixes, pending progress cells, and ellipses.

Stateful widgets use an animated one-cell braille marker while running:
`⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧`. Terminal states use `✓` for success, `✗` for failure,
and `!` for interruption.

All running built-in widgets in one `Footer.render()` receive the same animation
step, including group headers, nested children, and current `Slot` content. Each
widget selects its frame with `animation_step % len(frames)`, so animations may
use different frame counts. The step advances once after every successful widget
traversal. A widget-view exception does not advance it; a later fitting or
terminal-output failure does not roll it back. Different `Footer` instances keep
independent counters.

A direct widget `view()` that omits `animation_step` uses and advances that
widget's standalone counter. Footer and standalone counters are independent, so
switching between the two rendering modes may repeat a marker frame. Final
output uses the Footer's current step without advancing it. A stateful widget
with `show_marker=False` does not consume its standalone counter because it
does not select a frame. Footer still advances and forwards its shared step to
all widgets.

The default progress style uses `━` for completed cells, `╸` for the head, and
`─` for pending cells. `ProgressStyle.head` is always the last completed cell
while progress is between zero and total. For example, 5/10 over 10 cells
renders four filled cells, one head cell, and five empty cells.

Use `with_format()` on `StatusStyle`, `ProgressStyle`, `TreeStyle`, or
`EtaStyle` to derive a formatted copy without changing the underlying text.
Style construction rejects progress symbols with invalid measured widths and
status or tree symbols whose measured widths differ from their peers.

## Dark Or Light Background Detection

Use `has_dark_background(fallback=True, timeout=2)` only as an explicit startup
probe. It sends an OSC 11 terminal background-color query and briefly reads from
terminal input. The probe reads from `sys.stdin` and writes to `sys.stdout` by
default. Pass `input_stream=` or `output_stream=` when using different standard
streams.

Call it before creating `Footer`, before starting worker threads, and before
any `input()` prompt or other stdin reader can run. Do not call it while another
thread or prompt may read from stdin.

If the terminal is not interactive, does not answer before the timeout, or
returns an unsupported response, the function returns `fallback`.
`timeout=0` returns `fallback` without inspecting the streams or sending a
query. Pressing Ctrl-C during the probe restores the terminal input mode and
raises `KeyboardInterrupt`.

On Windows, the selected input stream must resolve to a console input-buffer
handle because the underlying reader consumes process console input. Streams
such as `NUL`, console output handles, and handles that cannot be verified return
`fallback` before the query is sent. Wrappers, duplicate descriptors, and
reopened `CONIN$` handles remain supported when Windows verifies their handles
as console input buffers.

The probe completes positive short writes from the reported offset. Invalid
write counts and expected terminal write failures use `fallback`.

On POSIX, expected `termios.error`, `OSError`, or `ValueError` during setup or
the query returns `fallback`. A failure while restoring the terminal input mode
raises `PresentationError` instead, because the terminal may remain in raw
mode. The original platform exception is available as `__cause__`. Unexpected
internal errors also propagate.

```python
from ansi_footer import DarkStyle, Footer, LightStyle, has_dark_background

style = DarkStyle() if has_dark_background(fallback=True) else LightStyle()

with Footer(style=style) as footer:
    ...
```

```python
import sys

from ansi_footer import DarkStyle, Footer, LightStyle, has_dark_background

style = DarkStyle() if has_dark_background(output_stream=sys.stderr) else LightStyle()

with Footer(stream=sys.stderr, style=style) as footer:
    ...
```

The examples use `--style auto` by default and call
`has_dark_background()` explicitly. Pass `--style default` for uncolored
Unicode, or `--style ascii` for ASCII-only output.

## Text Width And ANSI Content

Widget text, status text, progress labels, and progress units are trusted
one-line content, not arbitrary terminal streams. Plain values and
`Segment.text` reject ESC and C1 ANSI introducers. Use a `Segment` when content
needs terminal styling.

`Segment.prefix` and `Segment.suffix` may be empty or contain a concatenation
of complete SGR formatting sequences. Other CSI commands, every OSC command,
plain text mixed into a wrapper, and incomplete sequences raise `ValueError`.

Formatting is local to the Segment's own text. When a formatted Segment does
not end with a full SGR reset, rendering appends `ESC[0m`. A wrapper that already
ends with `ESC[m` or `ESC[0m` is unchanged. Do not use an empty or prefix-only
Segment as an open formatting control for later content.

The conservative full reset can clear formatting established outside the
Segment. The library cannot restore unknown outer terminal state because it
does not model that state.

The library does not validate unrelated control characters. Callers remain
responsible for keeping widget content compatible with the footer. Tabs,
newlines, carriage returns, BEL, and similar controls can break the
one-widget-line layout. Raw tabs are unsupported because their absolute stops
change when a group prefix moves a child widget; pass the intended spaces
instead.

The layout measures rendered text in terminal cells. SGR formatting does not
consume cells; CJK characters, combining sequences, emoji, and zero-width
joiner sequences are measured from their Unicode display behavior. Clipping
preserves grapheme and SGR boundaries and closes active formatting before later
footer content.

Use `Segment` when text and its formatting should remain separate. A segment
owns only its text and optional SGR prefix and suffix. It does not accept a
caller-supplied width or choose whether it can be truncated.

```python
from ansi_footer import Progress, Segment

Progress(
    label=Segment("Download", prefix="\033[1m", suffix="\033[0m"),
    total=100,
    unit=Segment("bytes", prefix="\033[2m", suffix="\033[0m"),
)
```

Plain strings cannot contain ANSI formatting. Keep formatting explicit through
`Segment(prefix=..., suffix=...)`.

Style symbols are also `Segment` objects. All running and terminal status
markers must have one common measured width. All tree prefixes must also share
one measured width. These invariants keep animation frames and nested lines
aligned without a second declared-width value.

`ProgressStyle.filled`, `head`, and `empty` must each occupy one cell.
`ProgressStyle.open` and `close` must occupy zero or one cell. Progress labels
and units are flexible; ratios, percentages, ETA values, and elapsed times are
kept atomic when the terminal becomes narrow.

The configured ellipsis marks truncation. It must contain exactly one grapheme
and occupy exactly one terminal cell; invalid custom styles raise `ValueError`.
The Unicode styles use `…`, and `ASCIIStyle` uses `~`. SGR formatting may be
attached through the segment wrappers; truncation contains that formatting so
it cannot affect later output.

Unicode ambiguous-width characters are treated as one cell. A terminal or font
can choose different display widths, so alignment can still vary for ambiguous
or newly introduced glyphs.

## Package Shape

The project uses the standard `src/` layout:

```text
src/
  ansi_footer/
```

The import package name is `ansi_footer`. The distribution name is
`ansi-footer`.

## Installation

Use these commands when consuming a tagged release. This repository is private,
so the calling environment must already be authenticated for GitHub access.

Install from a tag over HTTPS:

```console
python -m pip install "ansi-footer @ git+https://github.com/Kerrigan29a/py_ansi_footer.git@vX.Y.Z"
```

For private GitHub repositories, SSH avoids storing a token in project files:

```console
python -m pip install "ansi-footer @ git+ssh://git@github.com/Kerrigan29a/py_ansi_footer.git@vX.Y.Z"
```

In another project's `pyproject.toml`:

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

Then edit `.dev/py_ansi_footer` from the same editor or Codex session. The
editable install makes changes available immediately to project `A`.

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
main checkout:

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

Create a virtual environment and install development dependencies:

```console
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Runtime dependencies live in `project.dependencies`. Development tools live in
the `dev` optional dependency group in [pyproject.toml](pyproject.toml).
Ruff and ty target Python 3.9. Mypy checks the active interpreter, so each
CI job checks the types available on its own Python version.

Run checks:

```console
python scripts/verify.py
```

Format and fix lintable issues:

```console
python -m ruff format src tests examples scripts
python -m ruff check --fix src tests examples scripts
```

Run examples from the editable install:

```console
python examples/dynamic_pipeline.py --style ascii
python examples/simple.py --style ascii
python examples/thread_pool.py --style ascii
```

Build and verify distribution artifacts:

```console
python scripts/verify_distributions.py
```

Distribution verification requires `dist` to be absent or empty. It then checks
and smoke-tests exactly one wheel and one source distribution, rejecting any
additional artifact.

After changing the package version, refresh editable metadata before checking
the installed distribution version:

```console
python -m pip install -e ".[dev]"
python scripts/check_release_version.py vX.Y.Z --check-installed
```

## Release

Before releasing:

1. Update `__version__` in
   [src/ansi_footer/\_\_init\_\_.py](src/ansi_footer/__init__.py).
2. Run the checks.
3. Validate that the intended tag matches the package version.
4. Commit the version change.
5. Create and push a semantic version tag.

```console
python scripts/check_release_version.py vX.Y.Z --check-installed
git tag vX.Y.Z
git push origin main
git push origin vX.Y.Z
```

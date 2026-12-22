# ansi-footer

`ansi-footer` keeps status lines and progress bars at the bottom of an
interactive terminal. Ordinary `print()` output scrolls above them. Redirect
the stream to a file or pipe and the footer stays silent.

## Installation

Use Python 3.9 or newer. Install a published release from PyPI with pip.

```console
python -m pip install ansi-footer
```

To install from source, run this command in the checkout or unpacked source
directory.

```console
python -m pip install .
```

The Python import is `ansi_footer`. Its only runtime dependency is `wcwidth`,
which measures and clips text in terminal cells.

## Quick start

```python
import time

from ansi_footer import Footer, Progress

with Footer(clear_on_exit=False) as footer:
    progress = footer.add(Progress(label="Downloading", total=100))
    for _ in range(progress.total):
        time.sleep(0.03)
        progress.advance()
        footer.render()
    progress.finish_as_success()
```

`add()` returns the widget you passed in. Update it directly and call
`render()` whenever you want a new frame. The default `clear_on_exit=True`
removes the live area on exit. With `False`, the footer also prints a final
snapshot, including the success marker in this example. Closing the footer
leaves widget states unchanged.

The source distribution includes three demos. After installation, run them
from the source directory in an interactive terminal.

```console
python examples/simple.py
python examples/dynamic_pipeline.py
python examples/thread_pool.py --style ascii
```

The demos accept `auto`, `default`, `ascii`, `dark` or `light` for `--style`.
Only `auto`, the default for the demos, queries the terminal background.

## Public API

Import the following names from `ansi_footer`.

| Purpose | Names |
| --- | --- |
| Display and terminal | `Footer`, `PresentationError`, `has_dark_background` |
| Content | `Text`, `Status`, `StatusState`, `Progress`, `Segment` |
| Composition | `Slot`, `Group`, `GroupAll`, `GroupAny`, `GroupEtaMode` |
| Styles | `Style`, `DEFAULT_STYLE`, `ASCIIStyle`, `DarkStyle`, `LightStyle` |
| Style components | `StatusStyle`, `ProgressStyle`, `TreeStyle`, `EtaStyle` |

## Widgets

### Text and status

Use `Text` for a message that can change freely. Use `Status` for a task with
an outcome. Both accept plain values or a formatted `Segment`.

```python
from ansi_footer import Footer, Status, Text

with Footer(clear_on_exit=False) as footer:
    message = footer.add(Text("Starting", show_elapsed=False))
    connection = footer.add(Status("Connection"))
    footer.render()
    connection.finish_as_success()
    message.update("Ready")
```

A `Status` starts in `StatusState.RUNNING`. Choose exactly one of
`finish_as_success()`, `finish_as_failure()` or `finish_as_interrupted()`.
Finishing freezes elapsed time. Later updates and repeated finish calls
raise `RuntimeError`. A `Text` has no finish operation.

Pass `show_elapsed=False` to hide the timer. On a status, progress bar or
group header, `show_marker=False` hides the marker and its separator.
Each child controls its own display.

### Progress

Use `Progress` when you know the total. `update()` sets the absolute count
and `advance()` adds to it. You can also inspect a row without a terminal.

```python
from ansi_footer import ASCIIStyle, Progress

bar = Progress(total=10, show_elapsed=False, show_eta=False)
bar.update(4)
bar.advance()
assert bar.view(16, ASCIIStyle()) == ["#####.....  5/10"]
bar.advance(5)
bar.finish_as_success()
```

- `total` must be positive. `current` defaults to zero and must stay between
  zero and `total`, inclusive.
- `advance(amount=1)` accepts zero or a positive increment within that range.
- Counts must be plain integers. Invalid types, including booleans, raise
  `TypeError`. Out-of-range values raise `ValueError`.
- Reaching the total leaves the task running. Finishing records an outcome
  and preserves the current count, even after a partial transfer.

Progress bars in the same footer or group start and end in the same
columns. Labels are left-aligned and can carry a status marker. The widest
total sets the space for the counts. Optional units, percentages and
timers share columns too. Each nested group lays out its own bars.

```text
├ ✓ Index   ━━━━━━━━━━━━━━━━ 20/20 00:00:01
├ ⠙ Images  ━━━━━━━╸──────── 20/45 00:00:01 (℮ 00:00:02)
╰ ⠙ Archive ━━━━╸─────────── 20/70 00:00:01 (℮ 00:00:03)
```

Set `show_percent=True` to include a percentage. It reaches 100% only at
the total. On narrow terminals the label and unit can be shortened.
The ratio, percentage and time values appear in full or are omitted.

Elapsed time starts at construction, so create the bar when work begins.
The remaining-time estimate uses elapsed monotonic time and the current
count. An unknown ETA appears as `--:--:--`. A known ETA rounds up to whole
seconds. The ETA follows elapsed time at the right edge. When space is
tight, the ETA disappears first.

At the total, `eta_seconds()` returns zero until the bar finishes. After
any outcome it returns `None`. The ETA disappears while the bar and elapsed
time stay in place. Passing `show_eta=False` hides the estimate on this
row while allowing a parent group to query it.

### Slots

A `Slot` holds a place in a list of widgets. Use it when successive stages
should appear in the same position.

```python
from ansi_footer import Footer, Progress, Slot, Status

with Footer() as footer:
    stage = footer.add(Slot())
    scan = stage.set(Status("Scanning"))
    footer.render()
    scan.finish_as_success()

    copy = stage.set(Progress(label="Copying", total=3))
    for _ in range(copy.total):
        copy.advance()
        footer.render()
    copy.finish_as_success()
    stage.clear()
    footer.render()
```

An empty slot returns no rows. `set()` returns the new widget. Replacing or
clearing the slot leaves the displaced widget and its work under application
control. Calling `clear()` on an empty slot is safe. Keep the widget tree
acyclic. A slot rejects direct assignment to itself.

### Groups

Choose a group according to how you determine the outcome.

| Widget | Success rule | How to finish |
| --- | --- | --- |
| `Group` | The application decides. | `finish_as_success()`, `finish_as_failure()` or `finish_as_interrupted()` |
| `GroupAll` | Every participant succeeds. | `finish()` |
| `GroupAny` | At least one participant succeeds. | `finish()` |

```python
from ansi_footer import Footer, GroupAll, Status

with Footer(clear_on_exit=False) as footer:
    checks = footer.add(GroupAll("Checks"))
    for name in ("Sources", "Dependencies"):
        check = checks.add(Status(name))
        footer.render()
        check.finish_as_success()
    checks.finish()
```

`GroupAll` and `GroupAny` count children whose `state` is a `StatusState`.
A child can participate even if it renders no rows. Nested groups contribute
their own state. A slot contributes only its current occupant. Empty slots
and stateless children such as `Text` are ignored.

Calling `finish()` with no participants or with any participant still running
raises `RuntimeError` and leaves the group open. This also applies after one
child of a `GroupAny` succeeds. The application decides whether to cancel
other jobs and mark them interrupted. If the success rule fails, failure
takes precedence over interruption.

A manual `Group` can finish independently of its children. Use it when a
pipeline's result depends on earlier stages that have left a slot.
Replacing a slot after a group finishes leaves its outcome unchanged.

### Parallel estimates

Both aggregate groups default to `GroupEtaMode.NONE`. For parallel work,
pass `eta_mode=GroupEtaMode.PARALLEL` as in `examples/thread_pool.py`.
`GroupAll` takes the longest known remaining time among running participants.
`GroupAny` takes the shortest. If none of the running participants has an
estimate, the group ETA is unknown. Once all participants finish, it is
zero until the group closes. A closed group returns `None`.

## Custom widgets

Implement `view(columns, style, *, animation_step=None)`. Return a list of
strings that fit the supplied column budget, one string per terminal row.
An empty list takes no space. Containers pass the animation step through
to each child.

```python
from ansi_footer import ASCIIStyle, Status


class Indent:
    def __init__(self, child):
        self.child = child

    def view(self, columns, style, *, animation_step=None):
        if columns < 2:
            return []
        rows = self.child.view(columns - 2, style, animation_step=animation_step)
        return ["  " + row for row in rows]


item = Indent(Status("Working", show_elapsed=False))
assert item.view(20, ASCIIStyle(), animation_step=0) == ["  | Working"]
```

To participate in an aggregate group, expose a `state` property returning a
`StatusState`. An optional `eta_seconds()` method can return a finite,
non-negative real number or `None`. Booleans and non-real values raise
`TypeError`. Negative or non-finite estimates raise `ValueError`. Keep both
observations free of side effects. Group completion reads only states.
During that transition, re-entering the group raises `RuntimeError` except
when reading its state.

## Threading and output

Workers can update built-in widgets while another thread renders. Each
widget reads its own state under a lock. A group selects slot occupants
once per view, so its header estimate and child rows refer to the same
widgets. Counts can still change between those reads. A custom widget
shared between threads is responsible for synchronizing its own data.

A slot releases its lock before calling its child's `view()`. A concurrent
`set()` or `clear()` can return while the previous occupant is still being
drawn. The next view uses the new selection.

Keep footer operations and `print()` on one coordinator thread or serialize
them with a shared application lock. In `examples/thread_pool.py`, workers
report progress through a callback and the main thread handles terminal
output and the result of each future. The group header shows how many
downloads remain and leaves the window title alone.

## Styles and animation

Pass a style instance to `Footer(style=...)`.

| Style | Appearance |
| --- | --- |
| `Style()` | Uncolored Unicode. `DEFAULT_STYLE` is the default instance. |
| `ASCIIStyle()` | Uncolored ASCII markers, bars and tree prefixes. |
| `DarkStyle()` | Unicode with xterm-256 colors for dark backgrounds. |
| `LightStyle()` | Unicode with xterm-256 colors for light backgrounds. |

The Unicode presets use animated braille markers for running work, `✓` for
success, `✗` for failure and `!` for interruption. The colored presets use
blue, green, red and yellow respectively. Gray marks tree prefixes, empty
progress cells and ellipses.

Each footer starts its animation counter at zero. One render supplies the
same step to every widget, including nested groups and slots. Animated
widgets select `animation_step % len(frames)`. The counter advances after
all views return, even if a subsequent terminal write fails. A view that
raises leaves the counter unchanged. Final output uses the current step
without advancing it.

A direct call to a stateful widget's `view()` without an explicit step uses
its own counter when selecting a running marker. Passing an explicit step
or hiding the marker leaves that counter unchanged.

Styles are immutable. Use `with_format()` on a style component to change
only selected fields. An empty pair of strings removes one field's formatting.

```python
from dataclasses import replace

from ansi_footer import DarkStyle, Footer, Status

base = DarkStyle()
style = replace(base, status=base.status.with_format(success=("", "")))
with Footer(style=style, clear_on_exit=False) as footer:
    check = footer.add(Status("Connected"))
    check.finish_as_success()
```

## Text width and ANSI formatting

Give built-in widgets trusted, single-line content. Plain values and
`Segment.text` reject ESC and C1 ANSI introducers. Put complete SGR
formatting sequences in the optional `prefix` and `suffix` of a `Segment`.

```python
from ansi_footer import Footer, Progress, Segment

with Footer(clear_on_exit=False) as footer:
    bar = footer.add(
        Progress(
            label=Segment("Download", prefix="\033[1m"),
            total=100,
            unit=Segment("bytes", prefix="\033[2m"),
        )
    )
    bar.advance(100)
    bar.finish_as_success()
```

Rendering adds a full reset when a formatted segment needs one. A reset
can also clear formatting set outside the segment. Wrappers containing
plain text, partial escape sequences or cursor commands raise `ValueError`.
Keep tabs, line breaks, carriage returns and other control characters out
of content. A group prefix changes tab stops, so use spaces for alignment.

Layout measures rendered terminal cells. Clipping preserves grapheme and
SGR boundaries and closes active formatting. Ambiguous-width characters
count as one cell. Actual display width can vary with the terminal and font.

- Status markers must share a positive width. Tree prefixes have the same
  requirement within their own set.
- Progress `filled`, `head` and `empty` cells each occupy one column. The
  opening and closing delimiters each occupy zero or one. Partial cells
  round up. Between zero and the total, `head` marks the last filled cell.
- The ellipsis must be a single grapheme one cell wide. The Unicode styles
  use `…` and the ASCII style uses `~`.

## Detecting the terminal background

`has_dark_background()` sends an OSC 11 query and briefly reads terminal
input. Call it explicitly at startup, before worker threads, prompts or other
readers use stdin. It defaults to `sys.stdin` and `sys.stdout`. Select the
same output stream as the footer when writing elsewhere.

```python
import sys

from ansi_footer import DarkStyle, Footer, LightStyle, Status, has_dark_background

dark = has_dark_background(output_stream=sys.stderr)
with Footer(
    stream=sys.stderr, style=DarkStyle() if dark else LightStyle(), clear_on_exit=False
) as footer:
    footer.add(Status("Ready")).finish_as_success()
```

The default timeout is two seconds and `fallback` defaults to `True`.
Non-interactive streams, an unavailable or unrecognized response, and
expected query failures return the fallback. A zero timeout skips the
probe entirely. A negative timeout raises `ValueError`. Ctrl-C raises
`KeyboardInterrupt`.

On Windows the input stream must be a verified console input buffer. On
POSIX the probe temporarily changes the input mode and restores it on exit,
including after Ctrl-C. A restoration failure raises `PresentationError`
because the terminal may still be in raw mode. Unexpected errors propagate.

## Terminal behavior

### Live output

`Footer` uses [ANSI scrolling margins](https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences#scrolling-margins)
to keep a live area below ordinary output. Rendering never reads stdin
or queries the cursor position.

`Footer.supports_live_rendering` records the capability detected at
construction. It stays fixed even after a failure or after `finish()`.
A non-interactive stream or `TERM=dumb` disables live output, title changes
and the final snapshot. On Windows, `Footer` tries to enable virtual terminal
processing with `GetConsoleMode` and `SetConsoleMode`.

Live rendering needs a positive width and height. Positive `COLUMNS` and
`LINES` values take precedence independently over the stream's dimensions.
`Footer.columns` starts at zero and records the last successful render width.
A skipped or failed render leaves that value unchanged.

The first draw and changes in footer height make room by scrolling, then
place the cursor on the last row above the footer. If fewer than two rows
would remain for ordinary output, the footer shows a one-line warning.
A terminal with two rows or fewer hides the footer.

### Resizing and cleanup

`render()` and `clear()` observe changes in terminal height. After a resize,
the old rows may contain application output. The footer resets the scrolling
margins and leaves those rows alone. The next draw scrolls fresh rows into
place. A previous frame can remain in terminal history. A resize that is
reversed between calls cannot be detected.

If either dimension is unknown, `render()` skips widget views and releases
any existing live area without erasing uncertain rows. A later render with
both dimensions available can draw again.

`clear()` releases the live area and allows future renders. `finish()` also
closes the footer. Repeated calls to `finish()` or `clear()` are safe.
Adding widgets, rendering or changing the title after closing raises
`RuntimeError`. With `clear_on_exit=False`, the footer releases the scrolling
margins before requesting the final view. That ordinary text uses the current
width, the last successful width or finally 80 columns. The fallback is only
for formatting final text.

`set_title()` sends an OSC 2 window title. The footer asks the terminal
to save the original title before the first change and restore it on exit.
This requires the [xterm title stack](https://invisible-island.net/xterm/ctlseqs/ctlseqs.html#h2-Title-Modes).
Some terminals, including [Ghostty 1.4.0](https://github.com/ghostty-org/ghostty/blob/v1.4.0/src/termio/stream_handler.zig#L383-L389),
can change the title but ignore the save and restore requests. To preserve
the title across terminals, use `group.update()` for temporary messages.

### Handling presentation failures

When progress is optional, catch `PresentationError` around terminal
operations. Continue the work and still attempt cleanup.

```python
from contextlib import suppress

from ansi_footer import Footer, PresentationError, Progress


def process_batch(items, process):
    if not items:
        return

    footer = Footer()
    bar = footer.add(Progress(total=len(items)))
    show = footer.supports_live_rendering
    try:
        for item in items:
            process(item)
            bar.advance()
            if show:
                try:
                    footer.render()
                except PresentationError:
                    show = False
        bar.finish_as_success()
    finally:
        with suppress(PresentationError):
            footer.finish()


process_batch(["Index", "Images", "Archive"], print)
```

A positive short write resumes at the reported offset. Write and flush
failures from `OSError` or `ValueError`, including invalid write counts and
closed streams, raise `PresentationError` with the original error as
`__cause__`. Widget validation errors propagate separately.

A later render can redraw the live area. Once writing the final snapshot
begins, a failure may leave partial output. Retrying `finish()` resumes
cleanup without repeating that snapshot. If only a flush failed after a
completed write, the footer retries the flush. A failed title restore write
can be retried before the next title change or during cleanup.

If context manager cleanup raises `PresentationError` while an application
exception is active, the original exception remains primary. The cleanup
failure appears in `error.__notes__`, also shown in tracebacks on Python
3.11 and later. Other cleanup exceptions follow normal Python rules.

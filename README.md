# ansi-footer

Add live progress bars and ETAs to Python scripts without changing a single
`print()` call.

> **⚠️ WARNING!** This code may contain traces of banana.
>
> A team of minions wrote it under the strict supervision of their favorite
> villain.
> Their contract guarantees fair pay, afternoon naps, and unlimited
> organic bananas.
>
> If *minion-assisted development* isn't your vibe, no hard feelings.
> Take a banana for the road. 🍌

`ansi-footer` keeps progress bars and status lines at the bottom of your
terminal while messages and logs scroll above them. On
[supported terminals](#sharing-a-terminal), `auto_refresh` coordinates
redraws with your output, so your code doesn't need to share a lock with
the footer.

Requires Python 3.9 or newer. The footer stays silent when you redirect
its stream to a file or pipe. See the
[changelog](https://github.com/Kerrigan29a/py_ansi_footer/blob/main/CHANGELOG.md)
for release highlights and migration notes.

## Quick start

```python
from time import sleep

from ansi_footer import Footer, Progress, auto_refresh


def process(name):
    print(f"Processing {name}")
    sleep(1)  # Simulate work.


files = ["orders.csv", "items.csv", "returns.csv"]
with Footer(clear_on_exit=False) as footer:
    bar = footer.add(Progress(label="Files", total=len(files))).start()
    with auto_refresh(footer):
        for name in files:
            process(name)
            bar.advance()
    bar.finish_as_success()
```

The existing `process()` function can keep printing as usual. While it
runs, `auto_refresh` updates the display. Only `bar.advance()` moves the
count forward. After the first file, the ETA uses the average rate
measured so far.

`add()` returns the widget you passed in. Call `start()` when work begins.
Built-in tasks return themselves from `start()`, so you can chain the calls
for immediate work or add a task now and start it later. By default,
closing the footer removes the live area and leaves widget states unchanged.
Here, `clear_on_exit=False` keeps a final snapshot with the success marker.

If your program already has a loop that wakes regularly, you can call
`footer.render()` between writes. See [Threading and output](#threading-and-output)
for examples with a thread pool and a blocking call.

## Try the widgets

From the checkout or unpacked source distribution, use a Python environment
where you can import `ansi_footer`. Run the gallery in an interactive
terminal. Each heading gives the script name so you can run that example again.

```console
python examples
```

To focus on one widget, run its file directly.

| Widget | Command | What to watch |
| --- | --- | --- |
| `Text` | `python examples/text.py` | A shorter message replaces a longer one. |
| `Status` | `python examples/status.py` | Each task goes from a pending bullet to a spinner, then to its outcome. |
| `Progress` | `python examples/progress.py` | A new transfer and a resumed transfer have equal work left. |
| `Subtotals` | `python examples/subtotals.py` | Passed, skipped and failed tests share one bar. |
| `Slot` | `python examples/slot.py` | A spinner, a bar and a summary share one position. |
| `Group` | `python examples/group.py` | An optional cache failure leaves the installation successful. |
| `GroupAll` | `python examples/group_all.py` | One failed check fails the whole group. |
| `GroupAny` | `python examples/group_any.py` | One mirror succeeds and the application stops the remaining check. |

The remaining examples explore timing, layout and background work.

- `python examples/bouncing.py` shows activity when there is nothing to
  count. Watch the bullet turn into a spinner as cleanup starts. Narrow
  the window and widen it again. The moving block disappears and returns
  while `Clean up` stays in the same column.
- `python examples/unknown_total.py` turns a count into a bar when a
  manifest arrives.
- `python examples/rate.py` compares the average speed of two transfers.
- `python examples/estimators.py` compares four ETAs when the same
  transfer slows down halfway through.
- `python examples/custom_eta.py` compares estimates based on file count
  and file size while both rows display files per second.
- `python examples/linear_eta.py` estimates verification time from the
  number of files and their combined size.
- `python examples/outcomes.py` moves failed files into the verified
  subtotal when a retry succeeds.
- `python examples/compact_tree.py` shows how a tree fits a short terminal.
  Resize the window during the file check.
- `python examples/adaptive_tree.py` keeps the active check visible by
  choosing a tree, a summary or just the progress bar on each frame.
- `python examples/dynamic_pipeline.py` builds a backup tree one stage at a
  time. `auto_refresh` keeps it moving while a blocking scan prints a message.
- `python examples/thread_pool.py` queues three downloads for two workers.
  Each bar starts when a worker picks up the job.
- `python examples/window_title.py` reports completed tests in the tab title.
  Switch to another tab and watch the count change.

The demos accept `auto`, `default`, `ascii`, `dark` or `light` for `--style`.
Only `auto`, the default for the demos, queries the terminal background.

## Public API

Import the following names from `ansi_footer`.

| Purpose | Names |
| --- | --- |
| Display and terminal | `Footer`, `window_title`, `PresentationError`, `has_dark_background` |
| Time formatting | `format_elapsed`, `format_eta` |
| Periodic rendering | `auto_refresh` |
| Content | `Text`, `Status`, `StatusState`, `Progress`, `Subtotals`, `Segment` |
| Composition | `Widget`, `Slot`, `Group`, `GroupAll`, `GroupAny`, `GroupEtaMode` |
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
    footer.render()  # • Connection
    connection.start()
    footer.render()
    connection.finish_as_success()
    message.update("Ready")
```

`Status`, `Progress` and group headings begin in `StatusState.PENDING`.
The stationary `•` uses the tree branch color (`o` in ASCII). Only
`start()` switches a task to `StatusState.RUNNING` and starts its spinner
and clock. You can prepare labels, counts and totals while waiting.
Rendering and updates leave a pending task in the queue.

For a status, progress bar or manual `Group`, record one outcome with
`finish_as_success()`, `finish_as_failure()` or `finish_as_interrupted()`.
[Aggregate groups](#groups) derive their outcome with `finish()`.
Finishing freezes elapsed time. A task can also finish directly from
pending, for example when cancelled before it starts. It then has no
duration. A repeated start or finish, or an update after finishing,
raises `RuntimeError`. A `Text` has no task state and
measures time from construction.

Pass `show_elapsed=False` to hide the timer. On a status, progress bar or
group header, `show_marker=False` hides the marker and its separator.
Progress bars show a marker only when they have a label. Each child
controls its own display.

### Progress

Use `Progress` to count units of work. `update()` sets the absolute count
and `advance()` adds to it. You can also inspect a row without a terminal.

```python
from ansi_footer import ASCIIStyle, Progress

bar = Progress(total=10, show_elapsed=False, show_eta=False).start()
bar.update(4)
bar.advance()
assert bar.view(16, ASCIIStyle()) == ["#####.....  5/10"]
bar.advance(5)
bar.finish_as_success()
```

- `total` is a positive integer or `None`. `current` defaults to zero, must be
  non-negative and cannot exceed a known total.
- `advance(amount=1)` accepts zero or a positive increment within that range.
- Counts must be plain integers. Invalid types, including booleans, raise
  `TypeError`. Out-of-range values raise `ValueError`.
- Reaching the total leaves the task state unchanged. Finishing records an outcome
  and preserves the current count, even after a partial transfer.

When the current item changes, use `bar.update(1, label="Run offline · lake")`.
The next frame sees the new count and label together. The same bar keeps
its elapsed time, speed sample and place in the group. Omit `label` to
keep it, or pass `label=""` to clear it.

If the total is unknown, start with `Progress(total=None)`. The row shows
the count and unit, with optional speed, elapsed time and a supplied ETA.
Call `set_total(n)` once to add a bar. The count, timer and any supplied
estimate carry over. The total must cover all completed work. You can
also finish without ever supplying a total.

Progress bars in the same footer or group start and end in the same
columns. Labels are left-aligned and can carry a status marker. The widest
total sets the space for the counts. Optional units, percentages, speeds
and timers share columns too. Each nested group lays out its own bars.

```text
├ ✓ Index   ━━━━━━━━━━━━━━━━ 20/20 00:00:01
├ ⠙ Images  ━━━━━━━╸──────── 20/45 00:00:01 (ETA 00:00:02)
╰ ⠙ Archive ━━━━╸─────────── 20/70 00:00:01 (ETA 00:00:03)
```

Set `show_percent=True` to include a percentage. It reaches 100% only at
the total. On narrow terminals the percentage can replace the ratio.
Without a percentage, the label shortens to keep the count visible.
Numbers, units and times appear in full or are omitted. Widening the
terminal restores the missing fields.

### Speed and remaining time

Waiting time and work already complete at `start()` are excluded from
the estimate. Pass a resumed transfer's offset as `current` or set it
with `update()` before starting. For example, a bar that starts at 40
of 100 and reaches 50 in ten seconds estimates 50 seconds remaining.
`ETA` shows the estimated time remaining, rounded up to whole seconds.
It follows elapsed time at the right edge. With a known total and work
left, the automatic estimate reads `(ETA --:--:--)` until both elapsed
time and net progress are positive.

Pass `show_rate=True` to show the average speed since `start()`.
A bar with `unit="MiB"` reports MiB/s. The initial count is excluded.
The speed stays unknown until the first measured advance. It freezes on
finish. As a bar narrows, it drops speed first, then ETA, then elapsed time.
A counter without a total fits elapsed time first, then a supplied ETA if
it fits, then speed in any remaining space.

For downloads, pass `scale_bytes=True` and supply every count in bytes.
The count and total share a unit based on the total. Until the total is
known, the current count sets the unit. Byte counts display as integers
and larger units show one decimal place. The rate uses its own unit, so
a download can show `0.5/1.0 GiB` at `10.0 MiB/s`. Leave `unit` empty in
this mode. An ordinary `unit="B"` still shows the original integer counts.

```python
from ansi_footer import Progress

download = Progress(total=15_944_025, scale_bytes=True, show_percent=True).start()
download.update(15_944_024)  # 15.2/15.2 MiB   99%
download.advance()           # 15.2/15.2 MiB  100%
```

While a task is running, reaching the total takes priority over any
supplied estimate. `eta_seconds()` returns zero, including when
`set_total()` sets the target to the current count. Pending and finished
tasks return `None`. On completion, a bar or counter hides its ETA and
keeps the space it occupied so the elapsed time stays in place.
`show_eta=False` hides the estimate on this row while allowing a parent
group to query it.

When files vary in size, your application can estimate time from bytes
while the bar counts files. Supply remaining seconds with the count.

```python
from ansi_footer import Progress

bar = Progress(label="Extract", total=100, unit="files", show_rate=True).start()
bar.update(12, eta_seconds=None)  # Gathering samples.
bar.update(25, eta_seconds=42)
assert bar.eta_seconds() == 42
bar.advance()  # Resume automatic estimation.
```

Both `update()` and `advance()` accept `eta_seconds`. A finite nonnegative
number supplies the estimate, even before the total is known. Pass `None`
to show an unknown ETA. Each value stays fixed across refreshes until the
next count update. Omitting the argument or passing `"auto"` restores the
average-rate estimate. Percentages and speed still use the visible count.

#### Choosing an estimator

The default ETA uses the average rate since `start()`. To try another
model, import it from `ansi_footer.estimators`. Create one instance when
work begins and feed it cumulative counts as work completes.

| Estimator | When to try it |
| --- | --- |
| `AverageRateEstimator` | Work has a known weight. Report bytes or cost units while the bar counts files. |
| `MovingAverageEstimator` | A sustained speed change makes old measurements misleading. Set `window` in seconds. |
| `ExponentialMovingAverageEstimator` | Speed changes gradually. Set `half_life` in seconds to control how quickly old rates lose weight. |
| `MeanRevertingRateEstimator` | Speed dips or spikes temporarily. Set `time_scale` in seconds to control how quickly the forecast returns to the usual rate. Experimental. |
| `LinearCostEstimator` | Both opening a file and reading its contents take time. Supply file and byte counts together. |

```python
from ansi_footer import Progress
from ansi_footer.estimators import MovingAverageEstimator

bar = Progress(label="Download", total=100, unit="MiB").start()
estimate = MovingAverageEstimator(total=100, window=10)

def report(mib_done: int) -> None:
    bar.update(mib_done, eta_seconds=estimate.update(mib_done))
```

Call `report` from the code that receives the data. A supplied ETA stays
fixed between reports. The automatic ETA can change as time passes.
All estimators also work without a footer.

### Subtotals

Use `Subtotals` for mutually exclusive categories. Each marker supplies the
symbol in the legend and the color of its section of the bar. The rest of
the bar represents work still pending.

```python
from ansi_footer import DarkStyle, Footer, Subtotals

style = DarkStyle()
categories = {
    "passed": style.status.success,
    "skipped": style.status.interrupted,
    "failed": style.status.failure,
}
with Footer(style=style, clear_on_exit=False) as footer:
    tests = footer.add(Subtotals(total=12, categories=categories))
    tests.advance("passed", 8)
    tests.advance("skipped", 2)
    tests.advance("failed", 2)
    footer.render()
    tests.move("failed", "passed")
    assert tests.current == 12
    assert tests.counts == {"passed": 9, "skipped": 2, "failed": 1}
```

Provide one or more category names in display order. Markers can be plain
text or formatted `Segment` instances. The counts stay readable without
color. On narrow screens the bar disappears first, then the legend gives
way to the overall count.

`advance(category, amount=1)` counts new items. `move(source, target, amount=1)`
reclassifies items already counted. Totals and amounts must be non-negative
integers. Counts cannot exceed the total or drop below zero. Your program
tracks item identities and decides when a retry changes the result.
`counts` returns a snapshot. Like `Text`, this widget has no finish operation
and does not contribute a task state to a group.

### Slots

A `Slot` holds a place in a list of widgets. Use it when successive stages
should appear in the same position.

```python
from ansi_footer import Footer, Progress, Slot, Status

with Footer() as footer:
    stage = footer.add(Slot())
    scan = stage.set(Status("Scanning")).start()
    footer.render()
    scan.finish_as_success()

    copy = stage.set(Progress(label="Copying", total=3)).start()
    for _ in range(3):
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
    checks = footer.add(GroupAll("Checks")).start()
    tasks = [checks.add(Status(name)) for name in ("Sources", "Dependencies")]
    for check in tasks:
        check.start()
        footer.render()
        check.finish_as_success()
    checks.finish()
```

Starting a group activates only its heading. Each child has its own clock.
`GroupAll` and `GroupAny` count children whose `state` is a `StatusState`.
A child can participate even if it renders no rows. Nested groups contribute
their own state. A slot contributes only its current occupant. Empty slots
and stateless children such as `Text` are ignored.

Calling `finish()` requires at least one participant and an outcome from each.
Otherwise it raises `RuntimeError` and leaves the group open. This also applies after one
child of a `GroupAny` succeeds. The application decides whether to cancel
other jobs and mark them interrupted. If the success rule fails, failure
takes precedence over interruption.

A manual `Group` can finish independently of its children. Use it when a
pipeline's result depends on earlier stages that have left a slot.
Replacing a slot after a group finishes leaves its outcome unchanged.

### Parallel estimates

Choose what to predict independently of the success rule. Both `GroupAll`
and `GroupAny` accept the same `eta_mode`.

| Mode | Prediction for two running children with 2 s and 100 s left |
| --- | --- |
| `GroupEtaMode.NONE` (default) | No estimate. Useful for sequential stages. |
| `GroupEtaMode.PARALLEL` | 100 s until the last known task finishes, as in `examples/thread_pool.py`. |
| `GroupEtaMode.NEXT_COMPLETION` | 2 s until the next known completion, whether it succeeds or fails. |

Both modes ignore pending tasks and unknown estimates. If only one
running participant has a known ETA, both modes use it. If none does,
the result is `None` unless every participant has finished. A running
group with at least one participant then reports zero. Empty, pending
and closed groups return `None`.
Neither mode stops other jobs or changes when you can call `finish()`.

## Custom widgets

Use `format_elapsed(seconds)` and `format_eta(seconds)` to match the
built-in clocks. Sum durations before formatting. Elapsed time rounds down
and remaining time rounds up. Pass `None` for an unknown ETA.

Any object implementing `view(columns, style, *, animation_step=None)`
satisfies the `Widget` protocol. Return a list of strings that fit the
supplied column budget, one string per terminal row.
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


item = Indent(Status("Working", show_elapsed=False).start())
assert item.view(20, ASCIIStyle(), animation_step=0) == ["  | Working"]
```

To participate in an aggregate group, expose a `state` property returning a
`StatusState`. An optional `eta_seconds()` method can return a finite,
non-negative real number or `None`. Booleans and non-real values raise
`TypeError`. Negative or non-finite estimates raise `ValueError`. Keep both
observations free of side effects. Return `None` for an unknown estimate.
If a declared property or method raises, the group propagates the error.
Group completion reads only states. A failed state lookup leaves the
group open so you can retry `finish()`.
During `finish()`, a child can read its parent's state. Re-entering other
operations on that group from the same thread raises `RuntimeError`.
Other threads can render and read estimates while the outcome is being
decided, but attempts to change the group or finish it again are rejected.

For a custom bar label or ETA, use
`bar.update(count, label=name, eta_seconds=seconds)`. This updates both
the row and the estimate a parent reads.

Containers respect overrides on a subclass or an individual instance.
Overriding `Progress.view()` gives you control of the entire row, including
its column widths, even when calling `super().view()`. Overriding only
`eta_seconds()` changes the parent forecast. The row still uses its own
estimate and aligns with its siblings.

## Threading and output

Use one footer per terminal. If your program already has a loop that wakes
regularly, call `render()` there and print between frames. If a call can
block for seconds, wrap the existing code in `with auto_refresh(footer):`.
The work stays on the calling thread.

### With an existing thread pool

If you already submit work to a pool, refresh while waiting for results.
The timeout keeps the spinner and elapsed time moving between completions.
Here the caller prints each result between frames, so the messages and
the footer have a single writer.

```python
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from time import sleep

from ansi_footer import Footer, Progress


def download(name):
    sleep(1)
    return name


files = ["Index", "Images", "Archive"]
with Footer(clear_on_exit=False) as footer:
    bar = footer.add(Progress(label="Downloads", total=len(files))).start()
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = {pool.submit(download, name) for name in files}
        while pending:
            footer.render()
            done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            for job in done:
                name = job.result()
                bar.advance()
                print(f"Downloaded {name}")
    bar.finish_as_success()
```

In `examples/thread_pool.py`, each worker calls `bar.start()` and reports
progress through a callback. Queue time stays out of that bar's ETA.
The main thread handles all terminal output. It records each
outcome before propagating a worker exception.

### One blocking call without a pool

A slow directory listing can take several seconds without reporting any
progress. The listing runs on the calling thread and can print as usual.

```python
from time import sleep

from ansi_footer import Footer, Status, auto_refresh


def discover_files():
    sleep(1)
    print("Scanning subdirectories")
    sleep(1)
    return 10


with Footer(clear_on_exit=False) as footer:
    scan = footer.add(Status("Discovering files")).start()
    with auto_refresh(footer):
        count = discover_files()
    scan.finish_as_success()
    print(f"Discovered {count} files")
```

In `examples/dynamic_pipeline.py`, one `auto_refresh` block covers the
scan, copy and verification stages. The copy bar appears once the scan
has supplied a file count.

`auto_refresh(footer, interval=0.1)` draws once on entry, then waits the
specified number of seconds between draws. Use a positive interval up to
`threading.TIMEOUT_MAX`. If the initial draw fails, the block never starts.
A redirected footer stays silent and starts no threads.

Update widgets and window titles inside the block. Leave `render()`, `clear()`
and `finish()` to the code outside it. Exiting stops the timer and waits for
any draw in progress. The footer stays open. If a background operation
fails, the error surfaces on exit. If the work also fails, its exception
carries a note about the display error.

## Sharing a terminal

`auto_refresh` leaves Python's streams and their methods in place. You can
keep using `print()`, existing loggers, `os.write()` and child processes.
Files, pipes and standard input keep their destinations.

- **Windows consoles with virtual terminal processing** receive each complete
  update in one native console write. Standard descriptors stay in place.
- **POSIX terminals with PTY support**, including macOS and Linux, temporarily
  route descriptors 1 and 2 that share the footer's terminal through a
  pseudoterminal. This affects **all threads** and children that inherit
  those descriptors. A reader forwards output between frames. A partial line
  appears immediately and pauses redraws until a newline arrives. On exit,
  the helper drains pending output and restores the original descriptors.
  Earlier descriptor copies and direct writes to `/dev/tty` bypass the reader.

Wait for writers and children to finish before leaving the block. Concurrent
application writers can still interleave with each other. On other live
streams the timer runs, but the application must coordinate concurrent
output. Use manual rendering for interactive prompts, programs that control
the cursor or code that needs the original terminal device.

## Window and tab titles

Use `window_title()` to follow a job from another tab, with or without a
footer. The block sets the initial title and gives you a function to call
as work completes. No timer or input query is needed.

```python
from time import sleep

from ansi_footer import window_title

with window_title("Build", restore="Shell") as set_title:
    for step in ("Compile", "Test", "Package"):
        set_title(f"Build · {step}")
        sleep(2)
```

By default the terminal is asked to save its title on entry and restore it
on exit, including on Ctrl-C. This requires the
[xterm title stack](https://invisible-island.net/xterm/ctlseqs/ctlseqs.html#h2-Title-Modes).
Some terminals, including [Ghostty 1.4.0](https://github.com/ghostty-org/ghostty/blob/v1.4.0/src/termio/stream_handler.zig#L383-L389),
can change the title but ignore the save and restore requests. Pass
`restore="Shell"` to set a known title on exit and skip the stack entirely.
Use `stream=sys.stderr` if standard output is redirected. A file, a pipe
or `TERM=dumb` disables title output.

## Sharing widgets

Workers can update built-in widgets while another thread renders. Each
widget reads its own state under a lock. A group resolves each occurrence
of a slot once per view, including in nested groups. A built-in bar shares
one count and ETA sample with the headings above it. Subclasses that
inherit `view()`, `state` and `eta_seconds()` share that sample too.
Other tasks can still change while the tree is being drawn. A custom
widget shared between threads is responsible for synchronizing its own data.

A slot releases its lock before calling its child's `view()`. A concurrent
`set()` or `clear()` can return while the previous occupant is still being
drawn. The next view uses the new selection.

## Styles and animation

Pass a style instance to `Footer(style=...)`.

| Style | Appearance |
| --- | --- |
| `Style()` | Uncolored Unicode. `DEFAULT_STYLE` is the default instance. |
| `ASCIIStyle()` | Uncolored ASCII markers, bars and tree prefixes. |
| `DarkStyle()` | Unicode with xterm-256 colors for dark backgrounds. |
| `LightStyle()` | Unicode with xterm-256 colors for light backgrounds. |

The Unicode presets use `•` for pending work, animated braille for running
work, `✓` for success, `✗` for failure and `!` for interruption. The colored
presets use gray, blue, green, red and yellow respectively. The same gray
marks tree prefixes, empty progress cells and ellipses.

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
    ).start()
    bar.advance(100)
    bar.finish_as_success()
```

Rendering adds a full reset when a formatted segment needs one. A reset
can also clear formatting set outside the segment. Wrappers containing
plain text, partial escape sequences or cursor commands raise `ValueError`.
Keep tabs, line breaks, carriage returns and other control characters out
of content. A group prefix changes tab stops, so use spaces for alignment.

`ansi-footer` uses `wcwidth` to measure text in terminal cells. Clipping
preserves grapheme and SGR boundaries and closes active formatting.
Ambiguous-width characters count as one cell. Actual display width can
vary with the terminal and font.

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
expected query failures return the fallback. Ctrl-C raises `KeyboardInterrupt`.

Use `timeout=0` to skip the probe. Supply a finite number of seconds from
zero through `threading.TIMEOUT_MAX`. Invalid durations raise `ValueError`
before the probe touches either stream. Booleans raise `TypeError`.

On Windows the input stream must be a verified console input buffer. On
POSIX the probe temporarily changes the input mode and restores it on exit,
including after Ctrl-C. A restoration failure raises `PresentationError`
because the terminal may still be in raw mode. Unexpected errors propagate.

## Terminal behavior

### Live output

`Footer` uses [ANSI scrolling margins](https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences#scrolling-margins)
to keep a live area below ordinary output. Rendering never reads stdin
or queries the cursor position.

At a steady size, only changed rows are redrawn. Identical frames issue no
terminal commands. On terminals that support
[synchronized output](https://ghostty.org/docs/help/synchronized-output),
the updated rows and restored cursor appear together. The footer leaves
cursor visibility unchanged.

`Footer.supports_live_rendering` records the capability detected at
construction. It stays fixed even after a failure or after `finish()`.
A non-interactive stream or `TERM=dumb` disables live output and the
final snapshot. On Windows, `Footer` tries to enable virtual terminal
processing with `GetConsoleMode` and `SetConsoleMode`. The terminal needs
cursor positioning, save and restore, erasing and scrolling margins.
Support for colored text alone is insufficient.

A custom terminal stream without a file descriptor can report `isatty()`
and supply its dimensions via `COLUMNS` and `LINES`.

Live rendering needs a positive width and height. Positive `COLUMNS` and
`LINES` values take precedence independently over the stream's dimensions.
`Footer.columns` starts at zero and records the last successful render width.
A skipped or failed render leaves that value unchanged.

The first draw and a growing footer make room by scrolling. A shrinking
footer releases its extra rows. After a height change, the cursor sits on
the last row above the footer. If fewer than two rows
would remain for ordinary output, the footer keeps the leading rows and
summarizes the hidden rows on the last line. With just one available line,
only the row count is shown. A terminal with two rows or fewer hides the
footer. With `clear_on_exit=False`, the final snapshot can scroll.

### Keeping the active task visible

When the most important task is near the bottom, use `Footer(layout=...)`.
The callback receives the current width and usable height before clipping.
It selects one root widget for the entire frame. Return `None` to hide the
footer. Keep the widgets outside the callback so a resize preserves their
state.

```python
from ansi_footer import Footer, Group, Progress, Status

tree = Group("Install").start()
tree.add(Status("Download")).finish_as_success()
active = tree.add(Progress(label="Check files", total=2)).start()


def layout(columns, available_rows):
    if available_rows is None or available_rows >= 3:
        return tree
    return active if available_rows else None


with Footer(layout=layout, clear_on_exit=False) as footer:
    for _ in range(2):
        active.advance()
        footer.render()
    active.finish_as_success()
    tree.finish_as_success()
```

In a five-line terminal `available_rows` is three. Zero means no live
space. The final snapshot receives `None` for the height and can show the
whole tree. A selected root that exceeds the live budget still gets the
usual overflow summary. Use either a layout callback or `footer.add()`.
Redirected streams skip the callback entirely.

### Resizing and cleanup

A width change makes the next draw repaint all live rows. After a height
change, old rows may contain application output. The footer resets the
scrolling margins and leaves those rows alone. The next draw scrolls fresh
rows into place. A previous frame can remain in terminal history. A resize
that is reversed between calls cannot be detected.

If either dimension is unknown, `render()` skips widget views and releases
any existing live area without erasing uncertain rows. A later render with
both dimensions available can draw again.

`clear()` releases the live area and allows future renders. `finish()` also
closes the footer. Repeated calls to `finish()` or `clear()` are safe.
Adding widgets or rendering after closing raises
`RuntimeError`. With `clear_on_exit=False`, the footer releases the scrolling
margins before requesting the final view. That ordinary text uses the current
width, the last successful width or finally 80 columns. The fallback is only
for formatting final text.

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
    bar = footer.add(Progress(total=len(items))).start()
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

On a Python stream, a positive short write resumes at the reported offset.
During `auto_refresh` on a native Windows console, a short write fails the
frame. Sending the rest in another request could let application output
interrupt a cursor movement. Write and flush failures from `OSError` or
`ValueError` raise `PresentationError` with the original error as
`__cause__`. Widget validation errors propagate separately.

If recovery also fails, the next `render()`, `clear()` or `finish()` retries
cleanup. A changed height or an unknown dimension makes the previous rows
unsafe to erase. Once the stream accepts the cleanup commands or final
snapshot, a failed flush only requires another flush.

Even a failed write can leave part of the final snapshot on screen.
Retrying `finish()` never repeats that snapshot. The separate
`window_title()` block attempts restoration once. Repeating an uncertain
restore could remove another program's saved title.

If context manager cleanup raises `PresentationError` while an application
exception is active, the original exception remains primary. The cleanup
failure appears in `error.__notes__`, also shown in tracebacks on Python
3.11 and later. Other cleanup exceptions follow normal Python rules.

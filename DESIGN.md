# How ansi-footer works

A function that prints a message should work unchanged when a caller adds
a progress bar. [`Footer`](src/ansi_footer/footer.py) reserves rows at the
bottom of the terminal so messages scroll above them. On supported terminals,
[`auto_refresh`](src/ansi_footer/refresh.py) coordinates redraws with output
without requiring the function to acquire a lock.

The application reports completed work. The refresh timer only controls
when the terminal shows it. A slow operation can take many frames without
advancing the count.

## Where state changes

Follow a call to `bar.advance(eta_seconds=42)` through the next
`footer.render()`. A wrong number, a missing column and an old row left
on screen each have a different starting point.

| Question | Where to look |
| --- | --- |
| When does timing start or stop? | [Task state](src/ansi_footer/widgets/_state.py) changes the state and the [clock](src/ansi_footer/widgets/_elapsed.py) under the same lock. |
| Which ETA belongs to this count? | [Progress](src/ansi_footer/widgets/progress.py) stores the count and estimate together. `_estimates` selects the remaining seconds for both queries and rows. |
| Why does a parent show a different ETA? | In [groups](src/ansi_footer/widgets/group.py), `_aggregate_eta` combines running children's estimates. The separate `_outcome` rule uses states alone. |
| Which rows share columns? | [Container layout](src/ansi_footer/widgets/_layout.py) resolves slots and collects sibling bars. A custom view controls its own rows. |
| Which fields fit? | [Bar layout](src/ansi_footer/widgets/_bars.py) measures snapshots against the cell budget. Those widths last one frame. |
| Which rows need repainting? | [Frame planning](src/ansi_footer/_frame.py) turns old and new rows and terminal dimensions into commands without touching the stream. |
| What can a retry safely repeat? | [Footer](src/ansi_footer/footer.py) tracks accepted writes and safe erase positions. Only a successful flush makes a frame the basis for the next comparison. |

This keeps layout and comparison outside the output lock. The relay can
forward a log line while the renderer measures a tree. The renderer checks
for an unfinished line again under the lock before borrowing the cursor.

## Updates and rendering

In the [parallel download example](examples/thread_pool.py), workers call
`bar.advance()`. The coordinator calls `footer.render()`, prints messages
and records the outcome of each future. Many updates can happen between two
frames. This lets the application set the refresh rate independently of how
fast the workers run.

For a blocking call, [`auto_refresh`](src/ansi_footer/refresh.py) leaves the
work on the calling thread. The application keeps its call stack, context
variables and normal handling of return values, exceptions and Ctrl-C.
The helper draws once on entry. On a live terminal a timer thread
then waits on an event between renders. Leaving the block signals the
event and joins the timer before returning the terminal to the caller.
The platform code chooses the temporary writer. `Footer._use_writer()`
restores the original one even if setup or drawing fails, so the caller
can resume manual rendering. Redirected footers stay silent and start no threads.

An initial render failure prevents entry. A later failure stops the timer
and is reported when the block exits. If the application also fails, its
exception carries a note about the display failure. The application keeps
the footer open across stages and chooses the outcome of each widget.

## Sharing the terminal

The terminal has one cursor and one set of scrolling margins. A single
renderer owns them. Each built-in widget locks its own state, so application
threads can update widgets while the renderer takes a snapshot. All widget
views finish before the first cursor movement. Even a slow custom view
leaves the terminal available for ordinary output.

Manual rendering requires the application to print between frames. In
automatic mode the caller can be deep inside a library that writes to
either standard stream. A lock inside `Footer` alone cannot stop those
writes. Python's [binary stream locks](https://docs.python.org/3/library/io.html#multi-threading)
protect individual objects. [Replacing `sys.stdout`](https://docs.python.org/3/library/contextlib.html#contextlib.redirect_stdout)
also misses saved references, direct descriptor writes and subprocesses.

The unit of work is the sequence that borrows and returns the cursor.
Two application writes can still interleave with each other. On custom
streams or systems without either mechanism below, the timer can still
run but the application must coordinate other writers.

### Windows console

The [native writer](src/ansi_footer/_windows_console.py) sends the entire
update to [`WriteConsoleW`](https://learn.microsoft.com/en-us/windows/console/writeconsole)
in one request, counting UTF-16 code units. This includes any scroll needed
to reserve rows. [CPython's console writer](https://github.com/python/cpython/blob/3.14/Modules/_io/winconsoleio.c#L1096-L1140)
can split a large string into several requests. A timer using that path
could leave the cursor inside the footer between requests.

[Microsoft's console host](https://github.com/microsoft/terminal/blob/main/src/host/_stream.cpp#L699-L721)
holds its console lock while processing a request. This is a property of
that implementation. ANSI itself provides no exclusion between writers.
The application keeps its original console handles and streams. A short
native write triggers recovery because sending the remainder separately
would leave a gap for other output.

### POSIX pseudoterminal

The [output relay](src/ansi_footer/_relay.py) works at the same level as
[pytest's descriptor capture](https://docs.pytest.org/en/stable/how-to/capture-stdout-stderr.html).
It saves descriptors 1 and 2 when they share the footer's device and
temporarily points them at one [pseudoterminal](https://docs.python.org/3/library/os.html#os.openpty).
This keeps `isatty()` true and gives both streams one output queue. The
relay copies the terminal size on each tick. Only the real terminal
performs newline conversion.

The reader and renderer share one lock. The reader forwards bytes to the
original terminal and marks unfinished lines. The renderer waits for a
line boundary and holds the lock from the start of a frame through cursor
restoration and flush, including any short writes. The reader can drain
the queue during widget views, even if a view waits for a worker that is
printing more than the queue can hold. A native call holding the GIL can
delay both threads.

On exit the timer stops, application buffers flush, and the original
descriptors and inheritance flags are restored. A separate pipe wakes the
reader to drain the queue and exit. Closing a failed reader's end of the
pseudoterminal releases blocked writers. Writers must finish inside the
block. Earlier descriptor copies and direct access to `/dev/tty` bypass
this process-wide routing.

### Window titles

The [title context](src/ansi_footer/title.py) owns one save and restore
pair. It yields an update function that writes an OSC 2 command and
flushes the stream. An explicit exit title replaces both stack operations.
The context never reads terminal input. Leaving a footer open, closing it
or failing to draw a row has no bearing on the title's lifetime.

The POSIX relay forwards title bytes unchanged. A complete title command
occupies no cells, so the next frame can proceed without a newline. A
partial command pauses painting until the remaining bytes arrive. The
reader keeps only a short prefix across reads. An unfinished line of
ordinary text still needs its newline, even if a title follows it.

## Laying out a frame

`Footer` checks live output support at construction. Redirected streams stay
silent. For each live render it needs a current width and height. If either
is missing, it releases any live area and skips the widget views.

The [widget protocol](src/ansi_footer/_widget.py) passes a column budget, a
style and an animation step into `view()`. Each widget returns zero or more
rows. Containers forward the same step to their children so a newly added
spinner can join an animation already in progress.

In an 80-column terminal, a group with a two-cell tree prefix gives its
children 78 columns. The [container](src/ansi_footer/widgets/_layout.py)
takes one row snapshot of each built-in [progress bar](src/ansi_footer/widgets/progress.py)
in that list. It measures the label, counts, unit, percentage, rate and
timers across the rows, then gives every bar the same remaining width.
An instance or subclass that overrides `view()` controls its own layout.
Nested groups lay out their bars independently.

A counter with an unknown total uses its own row. After the count and
elapsed time, it reserves room for a supplied ETA if it fits. The rate
can use the remaining cells. Keeping that reservation when the ETA
disappears prevents the rate from reappearing on the final row.
`set_total()` brings the row into the shared layout.

For multiple bars, the initial label budget is half the available width
or the widest marker plus its separator, whichever is larger. The layout
reserves one cell for the track before fitting optional fields. Pending
bars reserve the timer columns without displaying elapsed time, speed or
an ETA. Finishing hides the ETA while preserving its width. A narrow
display drops the rate first, then the ETA, elapsed time and optional
units. When counts and percentages together would crowd out the bar,
one column holds a percentage for rows that request it and a ratio for
the others. Labels fit the remaining space.
On the smallest screens a complete value can occupy the entire row.
The next frame measures the current widgets again, so a resize or slot
replacement needs no cached widths.

In byte mode each snapshot keeps the integer counts for bar fill and
percentage alongside the formatted numbers used to measure columns.
The count and total share a binary unit. The automatic ETA uses the measured rate
in bytes per second. Only the displayed rate gets its own binary unit,
so learning the total cannot change how the speed reads. A scaled number
always keeps its unit, even when a sibling can drop its own.

Every bar uses `ProgressStyle.head` where a thick stroke meets the thin
track. The head replaces one filled cell and keeps the bar the same width.
The Unicode styles draw `━╸─` at this boundary.
A color change within the filled stroke keeps the line continuous.

[Subtotals](src/ansi_footer/widgets/subtotals.py) keeps one count per
category. A move changes both counts under the same lock. Rendering uses
one snapshot for the legend, total and bar. Both bars use the same
calculation for the filled cells, head and empty track. Rounding the
cumulative boundaries keeps adjacent colors together. Only the last
nonempty category draws the head while work remains.

[Segments](src/ansi_footer/segment.py) separate text from SGR formatting.
The layout code uses `wcwidth` to measure cells and clip at grapheme boundaries.
[Styles](src/ansi_footer/style.py) require equal widths within each set of
markers or tree prefixes so animation and nesting keep text aligned.

The [activity bar example](examples/bouncing.py) reserves the marker and
its separator before measuring the track. Below eight free cells it falls
back to a regular `Status`. Both layouts use the same animation step, so
resizing keeps the label in place and the spinner in sync with its siblings.
The moving block uses elapsed time since `start()` to keep its round trip
at four seconds regardless of the refresh interval.

Height is a decision for the whole frame. `Footer` reserves two rows for
ordinary output. An optional [layout callback](examples/adaptive_tree.py)
receives the current width and remaining height. It picks one root before
any views run. The default path uses all top-level widgets in insertion
order. Both paths use the same measurement for selection, clipping and
painting, including when a frame becomes empty.

If the tree overflows, the last available row reports how many rows are hidden.
The count includes every hidden line of a multiline widget. The renderer
preserves the original order and never interprets a widget's text or ANSI
formatting to decide which rows to show.

## Painting a frame

The renderer compares complete row strings, including their formatting,
with the last successfully flushed frame. With the same geometry, an
unchanged row costs no terminal output. A changed row is overwritten in
place. Erasing from the cursor to the end removes any old suffix. A row
that fills the width skips that erase because the cursor can still be on
the final character.

The first frame reserves space. Growing the tree scrolls only enough for
the additional rows and a normal output line. On streams that can split a
frame, the renderer writes the reservation separately. This lets cleanup
distinguish confirmed rows from possible application output after an
interruption. Shrinking the tree clears the rows returned to the application.
Changes in dimensions invalidate the comparison.

The renderer brackets a frame with [synchronized output](https://contour-terminal.org/vt-extensions/synchronized-output/)
so supporting terminals present it after the cursor has returned. At a
steady size all changed rows go into one write. Terminals that ignore
the synchronized update commands still benefit from incremental drawing.
Coordination with other writers is independent of synchronized output.

## Group membership and concurrency

Text and label updates convert application objects before taking the lock
that publishes the change. A slow `__str__` leaves the previous content
readable. Stateful widgets check that the task is still open when they
commit, so a concurrent finish cannot receive a late label.

A [group](src/ansi_footer/widgets/group.py) copies its heading and child
references under its own lock. After releasing it the renderer resolves
each [`Slot`](src/ansi_footer/widgets/slot.py) and reads child states and
estimates. Each nested aggregate supplies its selected children and
estimate to the same draw. A built-in progress row supplies both numeric
seconds and the formatted cells, even when the row hides its ETA.
Layout and ETA sampling both check for a custom `view()` on the instance
or its class. Sharing a sample with a parent also requires the built-in
`state` and `eta_seconds()`. Overriding just the estimate changes the
parent forecast while the bar still shares columns with its siblings.

Suppose a worker replaces download A with B while the group is computing
A's estimate. The current frame still draws A. The next frame can show B.
The selection lasts for one occurrence in one draw. Adding the same widget
twice samples it twice. Separate tasks can advance between samples, and
custom views and ETA providers still control their own observations.
A direct `eta_seconds()` call reads current values without rendering rows.

When a group closes, its elapsed time stays in the same column. Each
group remembers its ETA only after building all its rows. If a child
view raises, the group keeps its previous duration, including any day
count. It measures the hidden suffix again in the current style without
querying finished children. This is local to the group's view. Only
`Footer` knows whether a later terminal write succeeds.

An aggregate records which thread is calling `finish()`, then releases
its lock before reading child states. A child getter can read the parent
group's `state`. Calling its `view()` or `eta_seconds()` on that same
thread could read the children again, so the group rejects those calls.
A separate refresh thread can still draw the group. Attempts to change
the group or finish it again raise `RuntimeError` while `finish()` is in
progress. If a getter fails, the caller can fix the problem and retry.

## Task states and timing

`Status`, `Progress` and group headings begin in `PENDING`. A view can
draw a pending task many times without reading the clock or consuming a
spinner frame. Only `start()` transitions the task to `RUNNING`. The timer
starts under the same lock as the state change, so the first active frame
can include time spent in a blocking call. Each child starts independently.
In the [thread pool example](examples/thread_pool.py) a worker calls
`start()` when it picks up a job. Queued jobs keep the static marker.

The counter at `start()` includes the initial offset and any changes made
while pending. Learning the total later preserves the observations already
made. The automatic ETA uses the net increase since activation to measure speed
and the current count to compute the remaining work. Both the row and
its parent use the same calculation. A correction at or below the starting
count leaves the estimate unknown until progress exceeds that count again.

An application that knows the [size of each file](examples/custom_eta.py)
can supply its own remaining seconds with each count. The widget validates
the value on the calling thread and stores it with the count and label under
one lock. The row and parent group use the same rule to select the estimate.
Redrawing leaves the supplied value unchanged. A running task at its
target always reports zero, even when it learns the total after receiving
an estimate. The application controls when to collect samples and when
to resume automatic estimation.

### Estimating time outside the renderer

The [estimators](src/ansi_footer/estimators.py) use cumulative counts
and an injectable monotonic clock. The application owns the estimator
and serializes reports from workers. Only the resulting seconds cross
the widget boundary. Redrawing a row, querying a parent and resizing a
terminal cannot add samples. This also lets a recorded run exercise the
same models without a terminal or a background thread.

The [rate comparison](examples/estimators.py) measures one counter.
Changing its units from files to [known weights](examples/custom_eta.py)
reuses the same calculation. The moving window retains points near its
left edge for interpolation and merges dense reports to bound memory.
It stores the time and count of the last increase together. Repeating
a count moves the latest observation forward without extending the life
of a burst.

Exponential smoothing weights an interval by its duration so splitting
a constant-rate interval into smaller reports preserves its effect.

The experimental mean-reverting estimator uses the rate model from
[Probabilistic Progress Bars](https://people.tuebingen.mpg.de/mkiefel/projects/mlprogressbar/files/paper.pdf)
by Kiefel, Schuler and Hennig. The application chooses how long a speed
change tends to last. The estimator learns the usual rate in constant
space. The first and latest samples each carry half weight. Each adjacent
pair contributes its midpoint with weight `tanh(dt / (2 * time_scale))`.

At a horizon of `t` seconds, the forecast rate is
`mean + (latest - mean) * exp(-t / time_scale)`. Newton's method finds
when the integral of that rate reaches the remaining count. This gives
a single ETA without computing a distribution of completion times.
It can predict recovery even during a permanent slowdown. The default
ETA in `Progress` still uses the average since the task started.

The [file verifier](examples/linear_eta.py) needs two counters because
the cost of opening files and the cost of reading bytes are both
unknown. Five running sums fit the two costs by least squares. Integer
nanoseconds keep nearly equal sizes from losing precision when products
are subtracted. If one cost would be negative, the model fixes it at
zero and fits the other cost alone. Proportional inputs leave both
costs indistinguishable and the ETA unknown.

A download can reach its byte count and then fail verification. Reaching
the total therefore leaves the state unchanged. Recording the
[outcome](src/ansi_footer/widgets/_state.py) freezes elapsed time, preserves
the count and ends the remaining-time estimate. A task cancelled or
resolved before it starts can record an outcome without a duration.

| Group | Who determines the result |
| --- | --- |
| `Group` | The application chooses the outcome. |
| `GroupAll` | Every participant must succeed. |
| `GroupAny` | At least one participant must succeed. |

Aggregate groups resolve membership again at `finish()`. A child participates
if its `state` is a `StatusState`, even when it draws no rows. A widget
may omit `state` or `eta_seconds`. If a declared property raises `AttributeError`,
`_read_optional` checks for the declaration without invoking it again.
This keeps a failed lookup from silently excluding a child from the
outcome or forecast.

Both groups require at least one participant and reject closure while
any are pending or running. Even after one success in `GroupAny`, the
application decides whether to cancel the other jobs. If the success
rule fails, failure takes precedence over interruption.

The application selects a prediction independently of the outcome.
For either aggregate, `GroupEtaMode.PARALLEL` takes the longest known
duration among running children. `GroupEtaMode.NEXT_COMPLETION` takes
the shortest. A fast child can fail, so the latter predicts a completion
without promising success. Once all participants finish, an enabled
estimate is zero until the group closes. Closing depends only on states.

The [backup example](examples/dynamic_pipeline.py) adds each stage to a
`GroupAll` as it starts. Keeping the completed stages in the tree lets
them contribute to the final outcome. The group leaves parallel estimates
off because copying and verification happen in sequence.

## Restoring the terminal

After a vertical resize, the old footer coordinates may contain application
output. Once `Footer` observes a height change it leaves those rows alone
and scrolls fresh rows into place on the next draw. An old frame can remain
in terminal history.

If a write fails halfway through an update, the renderer sends a cancel
character to interrupt any partial escape sequence. It releases the
scrolling margins, clears only confirmed rows, moves the cursor back to
normal output and ends synchronized output. If recovery itself fails,
the next render or cleanup retries it. The footer keeps the last safe row
and its terminal height. A change in height or an unknown dimension
invalidates that row permanently, even if a later retry sees the original
height again. A width change alone leaves row positions valid.
Once the cleanup write succeeds, only the flush can be retried.
A later draw starts with a fresh reservation.

`Footer.finish()` releases the scrolling margins before requesting the optional
final view for `clear_on_exit=False`. The layout receives the measured width
and an unlimited height (`None`). This protects ordinary output even if a
custom view raises. Closing the display leaves widget states unchanged.

On a [stream](src/ansi_footer/_terminal_io.py), a short write gives an exact
offset to resume from. A write that raises can leave an unknown prefix on screen.
The footer can redraw live rows. Replaying a final snapshot could duplicate
ordinary output, so a later `finish()` retries a pending flush without
writing that snapshot again. The title context requests restoration once.
Repeating a pop after an ambiguous failure could consume an outer title.

The optional [background color query](src/ansi_footer/terminal.py) reads
terminal input. Applications run it explicitly before workers or prompts
start, so rendering itself never consumes keystrokes.

## Where to test a change

- [Layout properties](tests/test_properties.py) cover cell budgets, rounding, result counts and changed rows across many inputs.
- [Widget tests](tests/test_widgets.py) exercise layout, task states and group outcomes.
- [Concurrency tests](tests/test_widget_concurrency.py) check lock ordering, membership changes and application callbacks during rendering.
- [Pending tasks](tests/test_pending.py) check marker colors, activation and queue time.
- [Progress estimates](tests/test_progress_eta.py) cover supplied durations, unknown estimates and parallel groups.
- [Rate models](tests/test_estimators.py) and [batch costs](tests/test_linear_eta.py) use controlled clocks to check predictions independently of rendering.
- [Byte progress](tests/test_byte_progress.py) checks unit selection, resumed transfers and rate columns.
- [Activity bar tests](tests/test_bouncing.py) check label alignment across resizes, block motion and final outcomes.
- [Subtotal tests](tests/test_subtotals.py) cover classification, reclassification and color boundaries.
- [Footer tests](tests/test_footer.py) simulate resizes and failures during drawing and cleanup.
- [Refresh tests](tests/test_refresh.py) check thread ownership, completion and failures during a blocking call.
- [Relay tests](tests/test_relay.py) interrupt frames and exercise real terminals in isolated child processes.
- [Windows tests](tests/test_windows_refresh.py) check native writes and run a concurrent workload under ConPTY.
- [Terminal tests](tests/test_terminal.py) cover background queries and input mode restoration.
- [Title tests](tests/test_title.py) cover tab updates, restoration and failure handling.
- [Docstring examples](tests/test_documentation.py) exercise the public API used in the [reference](docs/api.rst).

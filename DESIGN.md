# How ansi-footer works

The application decides when to run work and refresh the display. Widgets
describe the work. [`Footer`](src/ansi_footer/footer.py) reserves rows at
the bottom of the terminal so ordinary `print()` output can scroll above them.

## Updates and rendering

In the [parallel download example](examples/thread_pool.py), workers call
`progress.advance()`. The coordinator calls `footer.render()`, prints messages
and records the outcome of each future. Many updates can happen between two
frames. This lets the application set the refresh rate independently of how
fast the workers run.

Each built-in widget locks its own state. The terminal has a single cursor
and one set of scrolling margins, so the application serializes footer
operations and ordinary output on one thread or under a shared lock.

## Laying out a frame

`Footer` checks live output support at construction. Redirected streams stay
silent. For each live render it needs a current width and height. If either
is missing, it releases any live area and skips the widget views.

The [widget protocol](src/ansi_footer/_widget.py) passes a column budget, a
style and an animation step into `view()`. Each widget returns zero or more
rows. Containers forward the same step to their children so a newly added
spinner can join an animation already in progress.

In an 80-column terminal, a group with a two-cell tree prefix gives its
children 78 columns. The [footer and group layout](src/ansi_footer/widgets/_layout.py)
takes one snapshot of each built-in [progress bar](src/ansi_footer/widgets/progress.py)
in that list. It measures the label, counts, unit, percentage and timers
across the rows, then gives every bar the same remaining width. Custom
widgets supply their own rows. Nested groups have independent columns.

When bars share a row layout, the label column takes at most half the
available width. The ETA occupies the last column after elapsed time.
Finishing removes the estimate from the output while keeping its width
in the calculation. A narrow display drops the ETA before elapsed time.
The next frame measures the current widgets again, so a resize or slot
replacement needs no cached widths.

[Segments](src/ansi_footer/segment.py) separate text from SGR formatting.
The layout code uses `wcwidth` to measure cells and clip at grapheme boundaries.
[Styles](src/ansi_footer/style.py) require equal widths within each set of
markers or tree prefixes so animation and nesting keep text aligned.

Height is a decision for the whole frame. Once the views return, `Footer`
counts their rows. It keeps two rows available for ordinary output, replacing
an oversized footer with a one-line warning or hiding it if space is tighter.

## Group membership and concurrency

A [group](src/ansi_footer/widgets/group.py) selects its children once per
view. Each [`Slot`](src/ansi_footer/widgets/slot.py) contributes its current
occupant, if any. The group uses that selection for both the header estimate
and the child rows. It releases its lock before calling child views.

Suppose a worker replaces download A with B while the group is computing
A's estimate. The current frame still draws A. The next frame can show B.
A's count may advance between the estimate and its row because each child
supplies its own snapshot when read.

## Finishing work

A download can reach its byte count and then fail verification. Reaching
the total therefore leaves a progress bar running. Recording the
[outcome](src/ansi_footer/widgets/_state.py) freezes elapsed time, preserves
the count and ends the remaining-time estimate.

| Group | Who determines the result | Parallel ETA when enabled |
| --- | --- | --- |
| `Group` | The application chooses the outcome. | None |
| `GroupAll` | Every participant must succeed. | Longest known remaining time |
| `GroupAny` | At least one participant must succeed. | Shortest known remaining time |

Aggregate groups resolve membership again at `finish()`. A child participates
if its `state` is a `StatusState`, even when it draws no rows. Both groups
require at least one participant and reject closure while any are running.
Even after one success in `GroupAny`, the application decides whether to
cancel the other jobs. If the success rule fails, failure takes precedence
over interruption.

Only the application knows which tasks run in parallel. With
`GroupEtaMode.PARALLEL`, running children with known estimates contribute
to the ETA. Once all participants finish, the estimate is zero until the
group closes. Closing depends only on states. A [sequential pipeline](examples/dynamic_pipeline.py)
can use a manual `Group` to account for earlier stages already replaced in a slot.

## Restoring the terminal

After a vertical resize, the old footer coordinates may contain application
output. Once `Footer` observes a height change it leaves those rows alone
and scrolls fresh rows into place on the next draw. An old frame can remain
in terminal history.

`Footer.finish()` releases the scrolling margins before requesting the optional
final view for `clear_on_exit=False`. This protects ordinary output even if
a custom view raises. Closing the display leaves widget states unchanged.

A [short write](src/ansi_footer/_terminal_io.py) gives an exact offset to
resume from. A write that raises can leave an unknown prefix on screen.
The footer can redraw live rows. Replaying a final snapshot could duplicate
ordinary output, so a later `finish()` retries pending cleanup such as a
flush or title restoration without writing that snapshot again.

The optional [background color query](src/ansi_footer/terminal.py) reads
terminal input. Applications run it explicitly before workers or prompts
start, so rendering itself never consumes keystrokes.

## Where to test a change

- [Widget tests](tests/test_widgets.py) exercise layout, outcomes and concurrent updates.
- [Footer tests](tests/test_footer.py) simulate resizes and failures during drawing and cleanup.
- [Terminal tests](tests/test_terminal.py) cover background queries and input mode restoration.

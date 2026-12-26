# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
During the 0.x series, minor releases can include breaking changes.

## [Unreleased]

## [0.9.0] - 2026-12-26

This release has the same API and behavior as `0.9.0rc1`.

### Changed

- **Breaking change.** In `has_dark_background()`, replace `timeout=False`
  with `timeout=0` and `timeout=True` with `timeout=1`. Boolean values now
  raise `TypeError`.

### Fixed

- Cleanup retries preserve application output after a change in terminal
  height or a loss of terminal dimensions.
- Groups respect per-instance overrides and share a single ETA sample with
  children that inherit the built-in behavior. Errors reading child states
  or estimates reach the caller.
- Group timers stay aligned after a failed child view. Counters without a
  known total keep elapsed time and speed in place when a supplied ETA
  disappears on completion.
- Invalid background query timeouts are rejected before accessing the terminal.

## [0.9.0rc1] - 2026-12-26

This release candidate is available on GitHub only.

### Changed

- **Breaking change.** Boolean timeouts in `has_dark_background()` now
  raise `TypeError`. Use `timeout=0` to skip the query or `timeout=1` to
  wait up to one second.

### Fixed

- Retrying a failed terminal cleanup after a height change or loss of terminal
  dimensions no longer erases rows that may contain application output.
- Groups report errors from child properties instead of silently omitting
  their states or estimates. A failed state lookup leaves the group open.
- Subclasses that inherit the built-in group or progress behavior now
  share one ETA sample with their parent headings on each draw.
- Groups honor a custom `view()` or `eta_seconds()` on an individual widget
  when drawing the tree.
- A failed child view leaves the previous ETA width in place when its
  group finishes.
- Finishing a counter with a supplied ETA and no known total keeps its
  elapsed time and rate in place when the ETA disappears.
- `has_dark_background()` rejects nonfinite and oversized timeouts before
  sending a query or changing terminal settings.

## [0.8.0] - 2026-12-24

This release has the same API and behavior as `0.8.0rc1`.

### Changed

Check these **breaking changes** when upgrading from `0.6.0` on PyPI.

- Call `start()` on each status, progress bar, and group when work begins.
  For immediate activation, use `bar = footer.add(Progress(total=100)).start()`.
- Replace `footer.set_title(text)` with `with window_title(text) as set_title:`.
  The title can now outlive the footer.
- For the shortest known ETA in `GroupAny`, use `GroupEtaMode.NEXT_COMPLETION`.
  `GroupEtaMode.PARALLEL` now shows the longest known ETA in both group types.

### Added

- Pass `eta_seconds` to `Progress.update()` or `Progress.advance()` to show
  progress in files while estimating time from bytes, for example.
  Choose from five models in `ansi_footer.estimators` or supply your own
  estimate.

### Fixed

- Nested groups use consistent estimates during redraws. Updating a label
  or checking child outcomes no longer holds the parent lock while calling
  application code.
- The bouncing bar keeps its label aligned across resizes. Group timers
  stay in place when a multi-day ETA disappears.

## [0.8.0rc1] - 2026-12-24

This release candidate is available on GitHub only.

### Changed

- **Breaking change.** Replace `footer.set_title(text)` with
  `with window_title(text) as set_title:`. Call `set_title(new_text)`
  inside the block, with or without a footer. Supply `restore="Shell"`
  to choose an exit title on terminals without a title stack.
- **Breaking change.** `GroupEtaMode.PARALLEL` now predicts the last
  known completion for both aggregate groups. For the former `GroupAny`
  behavior, pass `eta_mode=GroupEtaMode.NEXT_COMPLETION` to either group.

### Added

- Estimate remaining time independently of a terminal with
  `ansi_footer.estimators`. Choose an overall rate, a moving window, an
  exponential moving average, an experimental mean-reverting rate or a
  linear combination of two costs.
  Run `python examples/estimators.py` to compare the rate models.
- `python examples/linear_eta.py` estimates verification time from both file
  count and byte size while the bar reports files per second.
  [#19](https://github.com/Kerrigan29a/py_ansi_footer/issues/19)

### Fixed

- Slow message conversions no longer block rendering a text row, status
  or group heading. A task that finishes during conversion keeps its text.
- Nested group headings and rows now use the same slot occupants and
  progress estimates during a redraw. Child ETA providers run outside
  parent locks and are called once per occurrence.
- A group remains readable from another thread while `finish()` consults
  child states. Concurrent changes to the group are rejected.
- Elapsed time in a group heading stays aligned when a multi-day ETA
  disappears on completion.

## [0.7.0rc1] - 2026-12-24

This release candidate is available on GitHub only.

### Changed

- **Breaking change.** `Status`, `Progress` and group headings now wait in
  `StatusState.PENDING` until you call `start()`. To start work immediately,
  use `bar = footer.add(Progress(total=100)).start()`. Start each child
  separately. Time in the queue and work completed before activation no
  longer count toward speed or ETA.
- Pending tasks show a stationary `•` in the tree branch color (`o` in
  ASCII). The spinner and clock start together when work begins.

### Added

- Supply `eta_seconds` to `Progress.update()` or `Progress.advance()` to
  estimate by size while counting files. The row and parallel groups use
  the same estimate. Pass `None` while gathering samples or omit the
  argument to resume automatic estimation.
  [#18](https://github.com/Kerrigan29a/py_ansi_footer/issues/18)
- `python examples` runs the full gallery and prints each script name.
  The status and group examples now demonstrate pending tasks.

### Fixed

- The bouncing activity example keeps its spinner and label aligned when
  the track appears or disappears during a resize.
  [#17](https://github.com/Kerrigan29a/py_ansi_footer/issues/17)

## [0.6.0] - 2026-12-23

### Added

- Choose a footer layout based on the available width and height with
  `Footer(layout=...)`. Custom widgets can use the public `Widget`
  protocol and the `format_elapsed()` and `format_eta()` helpers.
- Display byte counts and speeds in binary units with `scale_bytes=True`.
  The rate selects its own unit independently of the transfer size.
- Change a progress label and its count together with
  `bar.update(count, label=...)`.
- Show activity during a blocking call with the bouncing example.

### Changed

- Built-in styles label remaining time with `ETA`.

### Fixed

- Requested percentages stay visible on narrow rows, including in trees.

## [0.5.0] - 2026-12-23

### Added

- Use `auto_refresh()` during blocking calls to coordinate redraws with
  ordinary terminal output on supported POSIX and Windows terminals.
- Count work with `Progress(total=None)`, supply a total later with
  `set_total()` and show speed with `show_rate=True`.
- Track outcomes with `Subtotals` and move items between categories after
  retries.

### Changed

- The minimum Python version dropped from 3.12 to 3.9.
- Sibling progress bars align their tracks and retain their width when
  an ETA disappears on completion. At a fixed terminal size, only changed
  rows are repainted.

### Removed

- `Group.finish_as_all_success()` and `Group.finish_as_any_success()`.
  Use `GroupAll` or `GroupAny` and call `finish()` to aggregate outcomes.

## [0.4.0] - 2026-08-11

### Added

- Hide individual status markers with `show_marker=False`.

### Changed

- Spinners share the footer's animation step. Custom widget views now
  accept the keyword argument `animation_step`.

## [0.3.0] - 2026-08-04

### Added

- Replace a widget in place with `Slot`.
- Check `Footer.supports_live_rendering` and catch `PresentationError`
  when terminal output is optional.

### Changed

- `Segment` replaced `Span`. Layout uses terminal cells and preserves
  grapheme boundaries when clipping text.

### Fixed

- Preserve ordinary output during terminal resizes and recover from
  interrupted writes and failed title restoration.

## [0.2.1] - 2026-07-10

### Fixed

- Pressing Ctrl+C during background detection restores terminal input
  mode and raises `KeyboardInterrupt`.

## [0.2.0] - 2026-07-09

### Added

- Choose the input and output streams for `has_dark_background()` so the
  query can use the same terminal as the footer.

## [0.1.0] - 2026-07-01

### Added

- First release with a live ANSI footer, text and status rows, progress
  bars, nested task groups, terminal titles and Unicode and ASCII styles.

[Unreleased]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.9.0...HEAD
[0.9.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.8.0...v0.9.0
[0.9.0rc1]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.8.0...v0.9.0rc1
[0.8.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.6.0...v0.8.0
[0.8.0rc1]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.7.0rc1...v0.8.0rc1
[0.7.0rc1]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.6.0...v0.7.0rc1
[0.6.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Kerrigan29a/py_ansi_footer/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Kerrigan29a/py_ansi_footer/releases/tag/v0.1.0

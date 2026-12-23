Messages and changing tasks
===========================

.. currentmodule:: ansi_footer

What changes when the next event arrives? A file scan updates a path.
A connection attempt ends in success or failure. A photo importer can
replace a spinner with a progress bar once it knows how many images to resize.

.. _examples/text.py:

Changing a message
------------------

Use a single :class:`Text` row while scanning. Watch the end of the path
as the name gets shorter. Each call to :meth:`Footer.render` clears the
old suffix. The timer is hidden so the changing path is easy to see.

.. literalinclude:: ../../examples/text.py
   :language: python
   :caption: `python examples/text.py` · :download:`Full script <../../examples/text.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

The final `update()` has no matching `render()`. The context manager reads
the latest widget values for its final snapshot because `clear_on_exit` is
false. You should see just `Found 42 files` after the footer closes.

.. _examples/status.py:

Recording an outcome
--------------------

Add all three :class:`Status` rows before the first frame. Each row waits
with a bullet until :meth:`Status.start` starts its spinner and timer.
Attach the reason for a failure or interruption **before** recording the
outcome. Finishing freezes the timer and closes the row to further updates.

.. literalinclude:: ../../examples/status.py
   :language: python
   :caption: `python examples/status.py` · :download:`Full script <../../examples/status.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

Watch the spinner move to the next task as each one finishes.
:func:`auto_refresh` owns the drawing during the pauses.

.. _examples/bouncing.py:

Showing activity without a count
---------------------------------

A blocking cleanup can take seconds without reporting any progress.
Run `python examples/bouncing.py`. For one second the row reads
`• Clean up` (`o Clean up` in ASCII). When work starts, a spinner replaces
the bullet and the clock starts at `00:00:00`. The moving block makes one
round trip every four seconds. Its position comes from elapsed time, so
changing the refresh interval changes only the smoothness.

.. literalinclude:: ../../examples/bouncing.py
   :language: python
   :caption: `python examples/bouncing.py` · :download:`Full script <../../examples/bouncing.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: track

Narrow the terminal to 27 columns, then widen it to 28. With this label
and the built-in styles, the extra column gives the track the eight cells
it needs. The compact :class:`Status` and the wider layout both use the
footer's animation step. Watch the spinner keep turning and `Clean up`
stay in the same column.

.. literalinclude:: ../../examples/bouncing.py
   :language: python
   :lineno-match:
   :pyobject: Bouncing

Pass your existing function as `work`. It runs on the calling thread.
Record the outcome and propagate exceptions to the caller.

.. literalinclude:: ../../examples/bouncing.py
   :language: python
   :lineno-match:
   :pyobject: run_cleanup

The first pause simulates time in a queue. Only the second pause counts
toward the final `00:00:05`. The success marker replaces the spinner and
the track disappears.

.. literalinclude:: ../../examples/bouncing.py
   :language: python
   :lineno-match:
   :pyobject: demo

When the operation reports a real count, use :class:`Progress` with
`total=None` to show that count until the total becomes known.

.. _examples/slot.py:

Replacing a widget in place
---------------------------

Keep a :class:`Slot` below the fixed heading. Its first occupant has no count
to report. Once the scan has produced a total, the next occupant is a
progress bar.

.. literalinclude:: ../../examples/slot.py
   :language: python
   :caption: `python examples/slot.py` · :download:`Full script <../../examples/slot.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-at: scan.finish_as_success()

`set()` returns the new occupant. Each stage can therefore keep a handle to
its own widget. Replacing it leaves the previous task's state alone.

.. literalinclude:: ../../examples/slot.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: resize = stage.set
   :dedent:

Only the heading and the final summary remain. To leave a history of all
the stages on screen, add each stage to a :class:`Group` as it starts.

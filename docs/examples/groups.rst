Task trees and outcomes
=======================

.. currentmodule:: ansi_footer

Decide who knows whether a group has succeeded. An installer may tolerate
an optional failure. A release check may demand every step. A downloader
may need only one working mirror.

.. _examples/group.py:

Allowing an optional failure
----------------------------

The installation contains a package and an optional cache. The package
can finish once the download and verification have succeeded.

.. literalinclude:: ../../examples/group.py
   :language: python
   :caption: `python examples/group.py` · :download:`Full script <../../examples/group.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-at: archive.finish_as_success()

The cache is a sibling of the package. Its failure changes the installation
message, but the application can still mark the outer :class:`Group`
successful. Both outcomes remain visible in the tree.

.. literalinclude:: ../../examples/group.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: cache = install.add
   :dedent:

.. _examples/group_all.py:

Requiring every check
---------------------

Use :class:`GroupAll` to make the failed documentation check decisive.
The unit tests finish last. Call :meth:`GroupAll.finish` once all three
checks have recorded their outcomes.

.. literalinclude:: ../../examples/group_all.py
   :language: python
   :caption: `python examples/group_all.py` · :download:`Full script <../../examples/group_all.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

The final task succeeds and the group fails. The order in which the checks
finish has no effect on the verdict.

.. _examples/group_any.py:

Accepting one working mirror
----------------------------

A successful nearby mirror satisfies the rule for :class:`GroupAny`.
The application still has to stop or await the outstanding fallback.
Observe the time between the first success and the group outcome.

.. literalinclude:: ../../examples/group_any.py
   :language: python
   :caption: `python examples/group_any.py` · :download:`Full script <../../examples/group_any.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

Calling :meth:`GroupAny.finish` while the fallback is running would raise
`RuntimeError`. The widget has no knowledge of how to cancel real network
operations.

.. _examples/pending.py:

Showing steps before they start
-------------------------------

Run `python examples/pending.py` to simulate a local Lean installation.
Compare the default bullet (`--marker 3`) with an open circle
(`--marker 1`) or a middle dot (`--marker 2`). The ASCII style uses `o`.

Each :class:`Slot` starts with a static row. The pending marker copies
the branch color. The group headings have no marker.

.. literalinclude:: ../../examples/pending.py
   :language: python
   :caption: `python examples/pending.py` · :download:`Full script <../../examples/pending.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-at: queue(root, "Clean up")

The active slot switches to :class:`Status` or :class:`Progress`.
Starting the clock here excludes time spent waiting. The offline check
uses one bar for both commands. :meth:`Progress.update` changes the label
and count together while the timer keeps running. On completion, another
static row shows the result and duration in the same position.

.. literalinclude:: ../../examples/pending.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: with auto_refresh(footer):
   :dedent:

.. _examples/compact_tree.py:

Fitting a tree into a short terminal
------------------------------------

Run the next script in a short terminal, then increase its height during
the scan. All file rows exist from the beginning. Keep updating them even
when only the summary of hidden rows is visible.

.. literalinclude:: ../../examples/compact_tree.py
   :language: python
   :caption: `python examples/compact_tree.py` · :download:`Full script <../../examples/compact_tree.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

The count near the top advances even when the file being updated is hidden.
The default `clear_on_exit=True` releases the live tree. The final `print()`
leaves one ordinary line in the scrollback. See :ref:`DESIGN:Restoring the
terminal` for the rules about scrolling margins and resizing.

.. _examples/adaptive_tree.py:

Keeping the running phase in view
---------------------------------

In `python examples/adaptive_tree.py`, shrink the window to five lines.
Three live rows remain. The summary replaces the completed steps, leaving
the current check visible. Shrink again to see the progress bar alone.
Both groups share that bar, so resizing preserves its count and clock.

.. literalinclude:: ../../examples/adaptive_tree.py
   :language: python
   :caption: `python examples/adaptive_tree.py` · :download:`Full script <../../examples/adaptive_tree.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-at: compact.add(active)

The callback selects a :class:`Widget` from the current frame's budget.
It can also use `columns` when the choice depends on width. Zero rows
hide the live display. The final call receives `None` and restores the
full summary even if the terminal is still too short for the live tree.

.. literalinclude:: ../../examples/adaptive_tree.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: def layout(
   :dedent:

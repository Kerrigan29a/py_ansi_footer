Keeping the display moving
==========================

.. currentmodule:: ansi_footer

Who gets control while work is in progress? A program that waits for
futures can draw each time the wait returns. A program inside one blocking
call needs another way to keep the timer moving.

.. _examples/thread_pool.py:

Drawing while waiting for a thread pool
---------------------------------------

The worker accepts a callback. It only needs to know when another MiB
has arrived, so the same function can run with or without a terminal.

.. literalinclude:: ../../examples/thread_pool.py
   :language: python
   :caption: `python examples/thread_pool.py` · :download:`Full script <../../examples/thread_pool.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: download

**Start each bar in its worker.** The calling thread queues three downloads
for two workers. Watch the third row stay pending until a worker calls
:meth:`Progress.start` and passes :meth:`Progress.advance` to `download`.
The dictionary connects each future to its row.

.. literalinclude:: ../../examples/thread_pool.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: files =
   :end-at: jobs[future] =
   :dedent:

The group shows the longest known remaining time among active downloads.
The queued download contributes no estimate until it starts. Hiding the
timers on the individual bars leaves their estimates available to the group.

**Refresh even when nothing finishes.** An empty `done` set is normal.
The wait timed out and the next iteration can immediately draw a new frame.
The calling thread handles both :meth:`Footer.render` and `print()`.

.. literalinclude:: ../../examples/thread_pool.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: pending = set(jobs)
   :end-at: bar.finish_as_failure()
   :dedent:

**Record the result before propagating errors.** On leaving the pool,
every row has an outcome. :meth:`GroupAll.finish` can now record the group
result. A failed future then raises its original exception in the caller.

.. literalinclude:: ../../examples/thread_pool.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: group.finish()
   :dedent:

.. _examples/dynamic_pipeline.py:

Refreshing during a blocking call
---------------------------------

The backup example starts with an existing directory scan. The function
has no callback, takes time and writes a message to standard output.

.. literalinclude:: ../../examples/dynamic_pipeline.py
   :language: python
   :caption: `python examples/dynamic_pipeline.py` · :download:`Full script <../../examples/dynamic_pipeline.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: discover_files

**Start with what is known.** Create the backup and its scan status.
The call to `discover_files()` stays on the calling thread. Inside
:func:`auto_refresh`, a timer draws the footer while the call is blocked.
Watch where the message about the excluded directory appears.

.. literalinclude:: ../../examples/dynamic_pipeline.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: with Footer
   :end-at: scan.finish_as_success()
   :dedent:

**Grow the tree as information arrives.** Once the scan returns a count,
append a copy bar and then a verification row. Both remain in the same
refresh block. They can update the widgets without calling `render()`.

.. literalinclude:: ../../examples/dynamic_pipeline.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: copy = backup.add
   :end-at: verify.finish_as_success()
   :dedent:

**Close the group after the timer stops.** Exiting the refresh block waits
for any draw in progress and restores the original writer. The caller
records the backup outcome on the open footer. Leaving the outer context
produces the final snapshot because this example sets `clear_on_exit=False`.

.. literalinclude:: ../../examples/dynamic_pipeline.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: backup.finish()
   :dedent:

For the limits of concurrent output on different terminals, see
:ref:`index:Sharing a terminal` in the user guide.

.. _examples/window_title.py:

Following tests from another tab
--------------------------------

Switch tabs during the run. The title counts completed tests while the
spinner continues between them. On Ctrl-C the demo marks both the
final row and the title as interrupted, then propagates the interrupt.

.. literalinclude:: ../../examples/window_title.py
   :language: python
   :caption: `python examples/window_title.py` · :download:`Full script <../../examples/window_title.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

Terminals with the xterm title stack restore the saved title on exit.
Others can keep the last update, such as ``Tests passed`` or
``Tests interrupted``. See :ref:`index:Window and tab titles` for a
standalone example with an explicit exit title.

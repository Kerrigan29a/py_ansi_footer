Counts, totals and transfer rates
=================================

.. currentmodule:: ansi_footer

A :class:`Progress` row answers two independent questions. How much work
is complete, and how fast has this run been? The difference matters when
a transfer resumes or its size arrives late.

.. _examples/unknown_total.py:

Learning the total during a transfer
------------------------------------

The first twelve updates count files as they arrive. There is no percentage
to display yet, even though the row requests one.

.. literalinclude:: ../../examples/unknown_total.py
   :language: python
   :caption: `python examples/unknown_total.py` · :download:`Full script <../../examples/unknown_total.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-before: print(

The manifest supplies the denominator. :meth:`Progress.set_total` keeps
the same counter and clock. The next frame shows 12 of 36 files and 33%.
The loop has only 24 files left to process.

.. literalinclude:: ../../examples/unknown_total.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: print(
   :dedent:

.. _examples/progress.py:

Resuming with an initial count
------------------------------

Both transfers need another 60 MiB. The resumed transfer already has 40 MiB,
so its bar starts partway across the track. Both bars advance by one MiB
per iteration.

.. literalinclude:: ../../examples/progress.py
   :language: python
   :caption: `python examples/progress.py` · :download:`Full script <../../examples/progress.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

After 30 iterations the counts are **30/60** and **70/100**. Their ETAs
should be close because both have 30 MiB left at the same measured speed.

.. _examples/rate.py:

Reading the rate
----------------

Both transfers report exact byte counts. With `scale_bytes=True`, the
image counter uses GiB and the patch counter uses MiB. Watch the rate
column after the first update. Both speeds should appear in MiB/s.

.. literalinclude:: ../../examples/rate.py
   :language: python
   :caption: `python examples/rate.py` · :download:`Full script <../../examples/rate.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

Each step adds 8 MiB to the image and 2 MiB to the patch, so the image
downloads about four times as fast. Its initial 768 MiB count toward
completion and contribute nothing to the measured rate. On a narrow
terminal, widen the window to reveal the rate column.

.. _examples/custom_eta.py:

Estimating by size while counting files
---------------------------------------

The two rows in `python examples/custom_eta.py` follow the same work.
At **8/16 files** the first row assumes the remaining files will take
about as long as the first eight. The second row knows that each remaining
file is five times larger. Compare the ETAs while both rows show the same
count and nearly identical speed in files per second.

.. literalinclude:: ../../examples/custom_eta.py
   :language: python
   :caption: `python examples/custom_eta.py` · :download:`Full script <../../examples/custom_eta.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

The second row passes `eta_seconds=None` until it has three samples. Then
the application multiplies seconds per MiB by the remaining MiB. The
calculation runs only when a file completes. Omit `eta_seconds` on a later
call to :meth:`Progress.update` or :meth:`Progress.advance` to return to
the estimate based on file count.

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

Now both transfers report exact byte counts. With `scale_bytes=True`,
the bar chooses a binary unit from the total. Both transfers run for
40 iterations, but the first advances three MiB at a time. Compare the
rate column once a few samples have arrived.

.. literalinclude:: ../../examples/rate.py
   :language: python
   :caption: `python examples/rate.py` · :download:`Full script <../../examples/rate.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

The first rate should be about three times the second. The 40 MiB already
present in the patch count toward completion and contribute nothing to
the measured rate. On a narrow terminal, widen the window to reveal the
rate column.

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
the same counter and clock. The next frame can show 12 of 36 files,
33% and an automatic ETA. The loop has only 24 files left to process.

.. literalinclude:: ../../examples/unknown_total.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: print(
   :dedent:

If you already have a forecast before the manifest arrives, pass
`eta_seconds` with the count. The counter can show that estimate even if
the total never arrives. On finish the time already spent stays in place
as the ETA disappears. See :meth:`Progress.eta_seconds` for what happens
when the reported total equals the current count.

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

.. _examples/estimators.py:

Watching a transfer slow down
-----------------------------

Run `make demo EXAMPLE=estimators`. Every row sees the same transfer.
For the first 30 MiB, each MiB takes about 0.05 seconds. Then the delay
quadruples. At **40/60 MiB**, about four seconds of simulated work remain.

.. literalinclude:: ../../examples/estimators.py
   :language: python
   :caption: `python examples/estimators.py` · :download:`Full script <../../examples/estimators.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

* **Average** still includes the fast first half, so its ETA is optimistic.
* **Window** forgets the fast samples once the last two seconds contain
  only slower work.
* **Exponential** halves the influence of the previous rate every half
  second. It responds gradually to the slowdown.
* **Mean reverting** treats the slowdown as temporary. With a two-second
  `time_scale` it predicts about 2.5 seconds at **40/60 MiB**. The bar
  rounds this up to **00:00:03**. Try a larger `time_scale` to make the
  latest rate persist longer in the forecast.

Each estimator reads the clock when the application reports work.
Redrawing a row leaves its estimate unchanged. For bursty transfers,
report completed batches so that a single tiny interval has less
influence on the latest rate. To compare a permanent slowdown with a
temporary dip, see
:ref:`CONTRIBUTING:Comparing ETA models`.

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

The second row passes `eta_seconds=None` until three files have finished.
Then :class:`~ansi_footer.estimators.AverageRateEstimator` uses MiB as
the unit of work. Any known integer weights work the same way. Pass their
sum as `total` and the cumulative weight of completed work to `update()`.
Omit `eta_seconds` on a later call to :meth:`Progress.update` or
:meth:`Progress.advance` to return to the estimate based on file count.

.. _examples/linear_eta.py:

Estimating verification time from files and bytes
-------------------------------------------------

Opening files takes time even when they are empty. Reading their contents
adds a cost that grows with the number of bytes. Run
`make demo EXAMPLE=linear_eta` to watch a verifier process four batches
of 128 files. The bar counts files and reports files per second throughout.

.. literalinclude:: ../../examples/linear_eta.py
   :language: python
   :lineno-match:
   :start-at: FILES_PER_BATCH =
   :end-before: def demo(

.. literalinclude:: ../../examples/linear_eta.py
   :language: python
   :caption: `python examples/linear_eta.py` · :download:`Full script <../../examples/linear_eta.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo

At **384/512 files** the verifier has read 1, 4 and 2 MiB in 1.5, 3 and
2 seconds. That works out to one second per batch plus half a second per
MiB. The last batch contains 3 MiB, so the estimate is **2.5 seconds**.
The row rounds up to `ETA 00:00:03`. Refreshing the row takes no new
samples. Only a completed batch changes the estimate.

The application passes cumulative file and byte counts to
:meth:`~ansi_footer.estimators.LinearCostEstimator.update`. The fitted
cost per file also works when batches have different file counts.
If the fixed cost is per request, count completed requests instead.

Choose the batch size and `min_samples` for your workload. Here the
first two batches show `ETA --:--:--`. If every batch has the same
average file size, the two costs cannot be separated. The estimator
keeps returning `None` until the averages vary.

**When to leave the ETA unknown.** Streaming extraction may have no
reliable output size. Pass `total_size=None` in that case, or omit
`eta_seconds` from the bar update to use the file rate alone. Even with
a known size, check the prediction against real runs. In
`one Venv Recipes trial <https://github.com/Kerrigan29a/py_ansi_footer/issues/19>`_,
combining both costs improved verification estimates but made extraction
estimates worse.

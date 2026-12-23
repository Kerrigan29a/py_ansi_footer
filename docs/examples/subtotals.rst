Classifying results and retrying
================================

.. currentmodule:: ansi_footer

A batch of checks can have several outcomes. Use :class:`Subtotals` when
each item belongs to at most one category and every category contributes
to a single completed count.

.. _examples/subtotals.py:

Three outcomes on one track
---------------------------

Choose markers in the order you want in the legend. With a colored style,
the marks for success, interruption and failure give the three sections
of the bar their colors. Here the application uses the interruption marker
for skipped tests.

.. literalinclude:: ../../examples/subtotals.py
   :language: python
   :caption: `python examples/subtotals.py` · :download:`Full script <../../examples/subtotals.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-before: with Footer

Classify each test once. :meth:`Subtotals.advance` increments both the
selected category and the overall count. Follow the match between the
legend and the track as the first tests are skipped and fail.

.. literalinclude:: ../../examples/subtotals.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: with Footer
   :dedent:

All 24 tests have a result. The final row contains **18 passed, 4 skipped
and 2 failed**. A full bar tells you that the batch is complete. The
legend tells you whether the checks passed.

.. _examples/outcomes.py:

Retrying a failed file
----------------------

The next batch has twelve files. The application remembers the two names
to retry. After the first pass, the counts are ten verified and two failed.

.. literalinclude:: ../../examples/outcomes.py
   :language: python
   :caption: `python examples/outcomes.py` · :download:`Full script <../../examples/outcomes.py>` · :ref:`Setup <download-setup>`
   :lineno-match:
   :pyobject: demo
   :end-before: for name in retry:

During the second pass the bar is already full. When a retry succeeds,
:meth:`Subtotals.move` transfers one item between categories. Calling
`advance()` again would count a thirteenth file and raise `ValueError`.

.. literalinclude:: ../../examples/outcomes.py
   :language: python
   :lineno-match:
   :pyobject: demo
   :start-at: for name in retry:
   :dedent:

Watch the failed count fall from two to zero while the overall ratio stays
at **12/12**. The app owns the filenames and the retry policy. The widget
owns just the counts.

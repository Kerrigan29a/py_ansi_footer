API reference
=============

For runnable code, start with the :doc:`user guide <index>` or the
:doc:`worked examples <examples/index>`. The :doc:`design notes <DESIGN>`
explain how the renderer and other terminal writers share the cursor.

In a Python shell, import `ansi_footer` and use `help(ansi_footer.Progress)`
to read the same docstrings. In the signatures below, `WidgetT` stands for
the type of the widget you pass in, including :ref:`custom widgets
<index:Custom widgets>`. For example, `Footer.add` returns that same widget.
`Self` means the concrete type of the receiver. Calling `start()` on a
subclass returns the same instance, while `with_format()` returns a copy.

.. py:module:: ansi_footer

Display and refresh
-------------------

.. autoclass:: Footer

.. autofunction:: auto_refresh

.. autofunction:: window_title

.. autofunction:: has_dark_background

.. autoexception:: PresentationError

Tasks and progress
------------------

.. autoclass:: Text

.. autoclass:: Status

.. autoclass:: StatusState()

.. autoclass:: Progress

.. autoclass:: Subtotals

Time formatting
---------------

.. autofunction:: format_elapsed

.. autofunction:: format_eta

Composition
-----------

.. autoclass:: Widget

.. autoclass:: Slot

.. autoclass:: Group

.. autoclass:: GroupAll

.. autoclass:: GroupAny

.. autoclass:: GroupEtaMode()

Text and styles
---------------

.. autoclass:: Segment

.. autoclass:: Style()

.. data:: DEFAULT_STYLE
   :type: Style

   The shared, uncolored Unicode style used by `Footer` when `style` is omitted.

.. autoclass:: ASCIIStyle()

.. autoclass:: DarkStyle()

.. autoclass:: LightStyle()

.. autoclass:: StatusStyle

.. autoclass:: ProgressStyle

.. autoclass:: TreeStyle

.. autoclass:: EtaStyle

Remaining time estimators
-------------------------

.. automodule:: ansi_footer.estimators

Worked examples
===============

Choose a task below. Each walkthrough explains what to watch in the terminal,
then shows the lines that produce it. The line numbers refer to the runnable
script, including when a step shows only part of a function.

Run `make demo` or `python examples` from the repository root in an
interactive terminal. The gallery runs every example and prints its
filename. To repeat just the installation plan, run
`make demo EXAMPLE=group`. To follow a retry with a dark color scheme, run
`python examples/outcomes.py --style dark`. Use `--style ascii` to compare
the same example without color or Unicode markers.

.. toctree::
   :maxdepth: 2

   messages
   progress
   subtotals
   groups
   refresh

.. _download-setup:

Running a downloaded script
---------------------------

1. Use **Full script** to download an example with its imports and entry point.
2. Save :download:`_demo.py <../../examples/_demo.py>` in the same folder.
   This helper selects a style and controls the simulated delays.
3. In that folder, run the script with `ansi-footer` installed. For example,
   run `python outcomes.py` to watch the retries. Redirecting output skips
   the delays and silences the footer.

# Development and releases

The [README](README.md) covers the public API and examples. The
[design notes](DESIGN.md) explain how the application, widgets and terminal
share responsibility for a frame.

## Project language

Use English for all project content, including identifiers, comments,
docstrings, user-facing messages, tests, examples, documentation, working
notes, commit messages, issues, and pull requests. Keep proper names in
their original spelling. Preserve multilingual test data when it exercises
terminal behavior such as character width or grapheme clipping.

## Development

Use Python 3.9 or newer. With GNU Make and a POSIX shell, run `make` from
the repository root. It prepares `.venv` and runs the local checks. To
choose an interpreter for a new environment, use `make setup PYTHON=python3.14`.
See `Makefile` for individual tasks, including
`make demo EXAMPLE=subtotals STYLE=dark`.

`make clean` removes `build/`, `dist/`, and local Python caches.
`make clean-all` (alias `make cleanall`) also removes `.venv/`.
Keep working notes and prototypes outside these directories.

To run the checks directly, use the following commands in a POSIX shell.

```console
python -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python scripts/verify.py
```

`make lint` runs Ruff and ty targeting Python 3.9. `make test` runs mypy
on the current interpreter, unit tests, doctests and the examples. The
examples run outside the checkout. To check Windows-specific types from
another platform, run `.venv/bin/python -m mypy --platform win32`. To
exercise a real Windows console, install `pywinpty==3.1.2` on Windows
with Python 3.10 or later and run the tests there. Only the ConPTY
integration test needs this package.

Run `make demo` to see the gallery in a terminal. To check marker alignment,
run `make demo EXAMPLE=bouncing` and resize between 27 and 28 columns
while the spinner runs. The track should appear at 28 columns and disappear
at 27. The label should stay in the same column from the pending marker
through the final check mark. Repeat with `STYLE=ascii` to check the ASCII
markers.

Add standalone examples to `examples/` with a `--style` option and a
`demo(style)` function. Include the module in `examples/__main__.py`. Use
`pause()` from `_demo.py` for simulated delays so redirected runs skip
them. Verification runs the gallery and each script whose name does not
start with `_`.

To try an unreleased change in another project, activate that project's
environment and run `python -m pip install -e /path/to/py_ansi_footer`.
Switch back to a PyPI release when the change ships.

## Comparing ETA models

Run `make compare-eta` or `python scripts/compare_estimators.py` to
replay eleven workloads with a simulated clock. No downloads or sleeps are
required. Each cell shows two percentages of the total run time.

- **Error** is the mean absolute difference between the predicted and
  actual finish times.
- **Shift** is the mean absolute change in predicted finish time between
  consecutive reports. A perfect countdown has zero shift.

Lower values are better. The report count shows how many updates have
predictions from every applicable model. The comparison skips warm-up
and completion, weights reports equally and marks missing inputs with
`-`. The synthetic scenarios use a ten-second window, a three-second
exponential half-life and a 30-second time scale for mean reversion.

Compare **Rate drop** with **Recovery**. Both transfers have 1,400 units
and slow from 50 to 10 units per second after 20 seconds. At 28 seconds
every model still sees the same history in both runs. One transfer stays
slow and takes another 32 seconds. The other recovers in ten seconds.

The [recorded samples](scripts/eta_samples.csv) come from one macOS x86-64
run on CPython 3.14.11. The workload read 154 top-level standard library
`.py` files in filename order, seven per batch. One pass verified SHA-256
digests against precomputed values. Another read and compressed each file
with `zlib.compress`. Each row records batch bytes and the two durations
in nanoseconds. The window, half-life and reversion time scale are 10, 3
and 30 ms for verification, 50, 15 and 150 ms for compression.

To compare another workload, add a case to
[`scenarios()`](scripts/compare_estimators.py). Supply elapsed seconds,
completed items and optional size **per batch**. The replay accumulates
the counts before calling each estimator. The scenario's scale factor
multiplies all three durations.

## Documentation

Sphinx reads the same Markdown files that GitHub displays. Each PyPI release
also uses the README as its project description.

| What to change | Where to edit |
| --- | --- |
| User guide and quick start | [README.md](README.md) |
| Release highlights and migration notes | [CHANGELOG.md](CHANGELOG.md) |
| Design decisions and terminal behavior | [DESIGN.md](DESIGN.md) |
| Development and releases | This file |
| API contracts, parameters and errors | Python docstrings. Add new exports to the [API index](docs/api.rst). |
| Runnable examples | The scripts in `examples/`. Explain them in the [walkthroughs](docs/examples/index.rst). |

Label each walkthrough with the script's path (for example,
`.. _examples/progress.py:`) so the command in the guide links to it.
Use Sphinx's `literalinclude` to show the code. Select a function with
`:pyobject:` or a smaller step with `:start-at:` and `:end-at:`.
This keeps excerpts in sync when lines move.

Record user-visible changes under **Unreleased** in `CHANGELOG.md` using
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Group entries
under Added, Changed, Deprecated, Removed, Fixed or Security. Omit empty
categories. Explain breaking changes with a short migration example.
When cutting a release, date its section as `YYYY-MM-DD`, update the
comparison links and leave **Unreleased** ready for the next change.

Run `make docs` from the repository root to preview the manual. Without
Make, use a Python environment with the documentation dependencies.

```console
python -m pip install -e ".[docs]"
python -m sphinx -W -b html docs build/docs
```

Start at `build/docs/index.html` and follow **Worked examples**. Opening
a nested HTML file directly in Safari can leave it without styles.

Commit the sources and leave `build/` out of Git. CI builds the manual
once and treats warnings such as missing code excerpts as errors. Sphinx
reads the examples without running them. The regular checks run the scripts
and docstring examples without requiring the documentation dependencies.

The [published manual](https://www.javierescalada.es/py_ansi_footer/) tracks
`main`. On each push to that branch, [CI and Pages](.github/workflows/cd.docs.yml)
runs the shared checks, then publishes the HTML from that run to GitHub
Pages. Pull requests, stable release tags and TestPyPI runs validate the
manual without deploying it.

### Before pushing or publishing

Check the exact revision before pushing a branch or tag, creating a GitHub
release or uploading to either package index.

1. Compare the Markdown guides, walkthroughs and docstrings with the code,
   examples, workflow triggers and version. Check the API index against
   the public exports of `ansi_footer` and `ansi_footer.estimators`.
2. Build the manual with `make docs`, inspect the affected pages and run
   the relevant examples. For layout changes, resize the terminal during
   `make demo EXAMPLE=compact_tree`. For output changes, check that the log
   message scrolls above the footer in `make demo EXAMPLE=dynamic_pipeline`.
3. For a package, verify the README and version in the wheel's `METADATA`
   and the source archive's `PKG-INFO`. The TestPyPI workflow adds a
   development suffix to the version.

Fix any discrepancies and repeat the affected checks before sharing.

## CI and publishing

[CI](.github/workflows/ci.yml) runs directly on pull requests targeting
`main` and is reused by each deployment workflow. It builds the source
archive and wheel once on Python 3.15, checks both with Twine and installs
each in isolation. It tests that wheel
on Linux with Python 3.9 through 3.15, including free-threaded 3.14 and 3.15.
It also runs the wheel on macOS and Windows with Python 3.15. The terminal
tests use native pseudoterminals on macOS and Linux and ConPTY on Windows.

The two package workflows have separate triggers and destinations. Each
calls CI and uploads the two files from that run only after all checks pass.
Only the upload job uses the matching token.

Both indexes are public. Each has its own accounts, tokens and release history.

| Index | GitHub Actions repository secret | Trigger |
| --- | --- | --- |
| [TestPyPI](https://test.pypi.org/manage/account/token/) | `TEST_PYPI_API_TOKEN` | Run [TestPyPI](.github/workflows/cd.test.yml) manually on `main` |
| [PyPI](https://pypi.org/manage/account/token/) | `PYPI_API_TOKEN` | Push a `vX.Y.Z` tag to run [CD](.github/workflows/cd.yml) |

Verify the email address on each account. Create a token scoped to
`ansi-footer` and save its full value, including `pypi-`, in the matching
[repository secret](https://github.com/Kerrigan29a/py_ansi_footer/settings/secrets/actions/new).
If the project does not exist on an index yet, use **Entire account** for
the first upload there. Then replace that secret with a
[project-scoped token](https://docs.pypi.org/publishing/publishing-to-pypi/)
and revoke the initial token on that index.

## Test a release on TestPyPI

In [Actions → TestPyPI](https://github.com/Kerrigan29a/py_ansi_footer/actions/workflows/cd.test.yml),
select **Run workflow**, choose `main` and start the run. The workflow must
be on the default branch for this button to appear.

The build appends `.devN` to the version in the runner's checkout, where
`N` is the workflow run number. For example, run 14 for `0.8.0` would build
`0.8.0.dev14`. A new run gets a new number. Re-running a failed job keeps
the original number. This leaves the repository version and tags untouched.

After CI passes and the upload succeeds, check the
[TestPyPI project](https://test.pypi.org/project/ansi-footer/). To try the
wheel in a fresh environment, substitute the version from the run summary.
Install the runtime dependency from PyPI, then fetch just the test wheel
from TestPyPI.

```console
python -m pip install "wcwidth>=0.8.2,<1"
python -m pip install --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: "ansi-footer==0.8.0.dev14"
python -m pip check
python -c "import ansi_footer; print(ansi_footer.__version__)"
```

## Release candidates on GitHub

Freeze features at `X.Y.Zrc1`. Reserve later candidates for fixes and
defer new features to the next minor release.

1. Set `__version__` in [the package](src/ansi_footer/__init__.py) to
   `X.Y.ZrcN`, date the changelog entry and run `make check` and `make docs`.
2. Push the reviewed commit to `main`. Once **CI and Pages** passes,
   record the commit SHA and download that run's `release-distributions`
   artifact.
3. Tag that commit as `vX.Y.ZrcN`. Create a GitHub prerelease for the tag
   and attach the verified wheel and source archive from the artifact.
   Test the public wheel URL in a fresh environment.

Candidate tags trigger neither package workflow. Both `make check-release`
and the PyPI workflow expect a stable `vX.Y.Z` tag.

## Release on PyPI

1. Set `__version__` in [the package](src/ansi_footer/__init__.py) and
   date the changelog entry. Replace `X.Y.Z` below with the stable version.
2. Run the checks with an empty or absent `dist/` directory. Make refreshes
   the editable metadata when the package version changes.

   ```console
   make check
   make docs
   make check-release TAG=vX.Y.Z
   make build
   ```

3. Inspect the files that will become public on PyPI. The wheel contains the
   library, type marker, license and metadata. The source archive also ships
   the README, changelog, build configuration, examples and `.gitignore`.
   Keep internal documentation out of the README because it is the public
   project description.

   ```console
   python -m zipfile -l dist/ansi_footer-X.Y.Z-py3-none-any.whl
   python -m tarfile -l dist/ansi_footer-X.Y.Z.tar.gz
   ```

4. Commit the changes and get them onto `main`. Replace `TESTED_COMMIT`
   with the SHA from the successful **CI and Pages** run for this version.
   Push only the release tag to start publication.

   ```console
   git tag -a vX.Y.Z TESTED_COMMIT -m "Release X.Y.Z"
   git push origin vX.Y.Z
   ```

5. Check [PyPI](https://pypi.org/project/ansi-footer/) and the GitHub
   release. In a clean environment run `python -m pip install "ansi-footer==X.Y.Z"`.

CD checks the tag against the source and installed versions. After PyPI
succeeds, the GitHub release attaches the same two files.

## Retry a failed upload

- If a secret is missing, set it and re-run failed jobs.
- For a partial TestPyPI upload, start a new manual run to get a fresh version.
- For a partial PyPI upload, compare the published file hashes with the
  verified artifacts before recovering. PyPI filenames cannot be reused.
  Ship changes under a new version and leave existing tags in place.
- If only the GitHub release fails, re-run that job alone.

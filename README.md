# py-progress

`py-progress` will provide small ANSI terminal status bars and progress widgets
for Python programs.

The project is not a curses UI framework. It should write plain ANSI escape
sequences to a text stream, keep normal `print()` output usable, and stay small
enough to understand in one pass.

## Scope

The first implementation target is a base status-bar renderer plus progress
widgets:

- a `StatusBar`-style base that owns the bottom `N` terminal lines;
- cursor restoration so, after each render, the cursor points to the line
  immediately above the status area;
- progress bars with a known total;
- progress indicators without a known total;
- widget state updates shaped like The Elm Architecture: `model`, `update`,
  and `view`;
- ANSI escape sequences only, without `curses` or similar terminal UI
  frameworks.

The design is inspired by the interaction model of these projects, not by a
source-compatible API:

- <https://github.com/Kerrigan29a/uiprogress>
- <https://github.com/Kerrigan29a/uilive>

## Current Status

This repository has been repurposed for the ANSI progress project. Product code
has not been implemented yet. The current files define the intended scope,
tooling shape, and agent-facing project state.

## Expected Python Shape

The package uses the standard `src/` layout:

```text
src/
  py_progress/
```

The import package name is `py_progress`. The distribution name is
`py-progress`.

The core should keep terminal effects at the boundary. Widget update and view
logic should be testable as ordinary Python functions that return plain render
data or strings before the status-bar shell writes ANSI sequences.

## Development Setup

Create a virtual environment and install the development extra:

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Runtime dependencies live in `project.dependencies`. Development-only tools
live in the `dev` optional dependency group in `pyproject.toml`.

## Verification

Once implementation starts, expected checks are:

- `ruff format --check`;
- `ruff check`;
- `ty check`;
- `mypy`;
- `python -m unittest discover`.

The exact command set can change when the first code and tests define the
repeatable verification path.

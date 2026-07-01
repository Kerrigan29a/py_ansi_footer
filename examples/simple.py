# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import random
import time
from collections.abc import Callable

from ansi_footer import (
    DarkStyle,
    Footer,
    GroupAll,
    GroupEtaMode,
    LightStyle,
    Progress,
    has_dark_background,
)

from _style_argument import explicit_style_from_name, parse_style_argument

################################################################################
# region Types
###

OnProgress = Callable[[], None]
TaskRun = Callable[[], bool]

# endregion
################################################################################
# region Task
###


def task_with_limit(name: str, total: int, on_progress: OnProgress) -> bool:
    for _ in range(total):
        time.sleep(random.uniform(0.01, 0.1))

        if random.random() < 0.3:
            print(f"Message from {name}")
        if random.random() < 0.007:
            print(f"{name} failed")
            return False

        on_progress()

    print(f"{name} finished successfully")
    return True


# endregion
################################################################################
# region Main
###


def _make_task(
    name: str,
    total: int,
    footer: Footer,
) -> tuple[TaskRun, Progress]:
    progress = Progress(label=name, total=total, unit="steps")

    current = time.monotonic()

    def on_progress() -> None:
        nonlocal current
        progress.advance()
        now = time.monotonic()
        if now - current > 0.1:
            footer.render()
            current = now

    def task() -> bool:
        return task_with_limit(name, total, on_progress)

    return task, progress


def _run_task(
    task: tuple[TaskRun, Progress],
    footer: Footer,
) -> bool:
    run, progress = task

    try:
        success = run()
    except Exception:
        progress.finish_as_failure()
        footer.render()
        raise

    if success:
        progress.finish_as_success()
    else:
        progress.finish_as_failure()
    footer.render()
    return success


def _run_until_failure(
    *tasks: tuple[TaskRun, Progress],
    group: GroupAll,
    footer: Footer,
) -> bool:
    for index, task in enumerate(tasks):
        remaining = len(tasks) - index
        group.update(f"Running {remaining} tasks")
        footer.set_title(f"{remaining} tasks remaining")
        footer.render()

        ok = _run_task(task, footer)
        if not ok:
            for _, pending_progress in tasks[index + 1 :]:
                pending_progress.finish_as_interrupted()
            return False

    return True


def main() -> None:

    style_name = parse_style_argument("Run sequential progress tasks.")
    if style_name == "auto":
        if has_dark_background():
            style = DarkStyle()
            print("Using DarkStyle.")
        else:
            style = LightStyle()
            print("Using LightStyle.")
    else:
        style = explicit_style_from_name(style_name)

    group = GroupAll("Starting", eta_mode=GroupEtaMode.NONE)

    print("Starting tasks...")
    with Footer(clear_on_exit=False, style=style) as footer:
        footer.add(group)
        tasks = (
            _make_task("Task 1", 10, footer),
            _make_task("Task 2", 20, footer),
            _make_task("Task 3", 30, footer),
        )
        for _, progress in tasks:
            group.add(progress)

        success = _run_until_failure(
            *tasks,
            group=group,
            footer=footer,
        )
        if success:
            group.update("All tasks complete!")
        else:
            group.update("Some tasks failed")
        group.finish()
        footer.set_title("0 tasks remaining")
        footer.render()


# endregion
################################################################################

if __name__ == "__main__":
    main()
